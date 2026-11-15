import base64
import calendar
import io
from datetime import date

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

CURRENCY = "₹"

COLOURS = {
    "background": "#0c0f0e",
    "title": "#eef2f0",
    "text": "#c3cbc7",
    "muted": "#8a9490",
    "grid": "#1f2523",
    "income": "#3ecf8e",
    "expense": "#ec9a5b",
    "net": "#d4dbd7",
    "overspent": "#f2766e",
    "accent": "#3ecf8e",
    "pie": ["#e0904f", "#6f8cf0", "#c9b23f", "#b565a8", "#3fb0c0"],
}


def use_chart_colours(new_colours):
    COLOURS.update(new_colours)
    plt.rcParams.update({
        "figure.facecolor": COLOURS["background"],
        "axes.facecolor": COLOURS["background"],
        "axes.edgecolor": COLOURS["grid"],
        "axes.labelcolor": COLOURS["text"],
        "axes.titlecolor": COLOURS["title"],
        "axes.titlesize": 12,
        "axes.titleweight": "semibold",
        "axes.titlelocation": "left",
        "axes.titlepad": 12,
        "axes.labelsize": 9.5,
        "axes.grid": True,
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "grid.color": COLOURS["grid"],
        "grid.linewidth": 0.8,
        "xtick.color": COLOURS["muted"],
        "ytick.color": COLOURS["muted"],
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.frameon": False,
        "legend.fontsize": 9,
        "legend.labelcolor": COLOURS["text"],
    })


use_chart_colours({})

EXPORT_COLUMN_NAMES = {
    "transaction_id": "Transaction ID",
    "transaction_name": "Name",
    "amount": "Amount",
    "transaction_type": "Type",
    "transaction_date": "Date",
    "transaction_time": "Time",
    "description": "Description",
}

MAX_IMPORT_ROWS = 5000
MAX_AMOUNT = 9999999999.99

REQUIRED_IMPORT_COLUMNS = ["transaction_name", "amount", "transaction_type", "transaction_date"]
OPTIONAL_IMPORT_COLUMNS = ["transaction_time", "description"]
OTHER_HEADINGS = {"name": "transaction_name", "type": "transaction_type",
                  "date": "transaction_date", "time": "transaction_time"}
MIN_EXPENSES_FOR_HISTOGRAM = 5
X_AXIS_TITLES = {"day": "Hour of the day", "month": "Day of the month", "year": "Month"}


def format_money(value, show_plus=False):
    value = float(value or 0)
    whole, decimals = f"{abs(value):.2f}".split(".")
    if len(whole) > 3:
        head, last_three = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        groups.insert(0, head)
        whole = ",".join(groups) + "," + last_three
    sign = "−" if value < 0 else ("+" if show_plus and value > 0 else "")
    return f"{sign}{CURRENCY}{whole}.{decimals}"


def get_period_dates(period, reference_date):
    year, month = reference_date.year, reference_date.month
    if period == "day":
        return reference_date, reference_date, reference_date.strftime("%d %B %Y")
    if period == "year":
        return date(year, 1, 1), date(year, 12, 31), str(year)
    days_in_month = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, days_in_month), reference_date.strftime("%B %Y")


def get_bucket_labels(period, end_date):
    if period == "day":
        return [f"{hour:02d}:00" for hour in range(24)]
    if period == "year":
        return [calendar.month_abbr[month] for month in range(1, 13)]
    return [str(day) for day in range(1, end_date.day + 1)]


def make_dataframe(rows, period):
    df = pd.DataFrame(rows)

    df["amount"] = df["amount"].astype(float)
    df["transaction_date"] = pd.to_datetime(df["transaction_date"])

    df["signed_amount"] = np.where(df["transaction_type"] == "income",
                                   df["amount"], -df["amount"])
    if period == "day":
        df["bucket"] = [time.hour for time in df["transaction_time"]]
    elif period == "year":
        df["bucket"] = df["transaction_date"].dt.month
    else:
        df["bucket"] = df["transaction_date"].dt.day
    return df


def make_bucket_table(income_rows, expense_rows, labels, period):
    first_bucket = 0 if period == "day" else 1
    zeros = pd.Series(0.0, index=range(first_bucket, first_bucket + len(labels)))

    table = pd.DataFrame({
        "Income": zeros.add(income_rows.groupby("bucket")["amount"].sum(), fill_value=0),
        "Expense": zeros.add(expense_rows.groupby("bucket")["amount"].sum(), fill_value=0),
    })
    table["Net"] = table["Income"] - table["Expense"]
    table.index = labels
    return table


def totals_by_name(rows, max_items):
    names = rows["transaction_name"].str.strip().str.title()
    names = names.str.replace("$", r"\$", regex=False)
    by_name = rows.groupby(names)["amount"].sum().sort_values()
    if len(by_name) > max_items:
        others_total = by_name.iloc[:-(max_items - 1)].sum()
        by_name = pd.concat([pd.Series({"Others": others_total}), by_name.tail(max_items - 1)])
    return by_name


def summarise(df, expense_rows, start_date, end_date):
    totals = df.groupby("transaction_type")["amount"].sum()
    overview = pd.Series({"Income": totals.get("income", 0.0),
                          "Expense": totals.get("expense", 0.0)})
    number_of_days = (end_date - start_date).days + 1

    summary = {
        "income": overview["Income"],
        "expense": overview["Expense"],
        "net": df["signed_amount"].sum(),
        "count": len(df),
        "expense_count": len(expense_rows),
        "average_daily_expense": overview["Expense"] / number_of_days,
        "savings_rate": None,
    }
    if overview["Income"] > 0:
        summary["savings_rate"] = round(summary["net"] / overview["Income"] * 100, 1)

    if len(expense_rows) > 0:
        expense_amounts = np.array(expense_rows["amount"].tolist())
        expense_series = pd.Series(expense_amounts)
        percentile_75 = np.percentile(expense_amounts, 75)
        big_expenses = expense_series[expense_series > percentile_75]
        largest = expense_rows.iloc[int(np.argmax(expense_amounts))]
        summary.update(percentile_75=percentile_75,
                       big_expense_count=len(big_expenses),
                       big_expense_total=big_expenses.sum(),
                       largest_expense_name=largest["transaction_name"],
                       largest_expense_amount=largest["amount"])
    return summary


def get_top_expenses(expense_rows, how_many=5):
    biggest = expense_rows.sort_values("amount", ascending=False).head(how_many)

    result = []
    for index, row in biggest.iterrows():
        result.append({
            "name": row["transaction_name"],
            "amount": row["amount"],
            "date": row["transaction_date"].date(),
        })
    return result


def get_breakdown_rows(table):
    active = table[(table["Income"] > 0) | (table["Expense"] > 0)].copy()
    active.loc["Total"] = active.sum()
    return [{"label": label, "income": row["Income"], "expense": row["Expense"],
             "net": row["Net"]} for label, row in active.iterrows()]


def get_monthly_breakdown_rows(monthly_rows):
    monthly = pd.DataFrame(monthly_rows)
    monthly = monthly.rename(columns={"month_name": "label"})
    monthly = monthly.drop(columns=["month_number"])
    monthly["income"] = monthly["income"].astype(float)
    monthly["expense"] = monthly["expense"].astype(float)
    monthly["net"] = monthly["income"] - monthly["expense"]
    rows = monthly.to_dict("records")
    rows.append({"label": "Total", "income": monthly["income"].sum(),
                 "expense": monthly["expense"].sum(), "net": monthly["net"].sum()})
    return rows


def money_axis(value, position):
    if abs(value) >= 100000:
        return f"{CURRENCY}{value / 100000:g}L"
    if abs(value) >= 1000:
        return f"{CURRENCY}{value / 1000:g}K"
    return f"{CURRENCY}{value:g}"


def save_chart(figure):
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=130, bbox_inches="tight")
    plt.close(figure)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return "data:image/png;base64," + encoded


def show_x_labels(axis, labels):
    step = int(np.ceil(len(labels) / 12))
    positions = np.arange(0, len(labels), step)
    axis.set_xticks(positions)
    axis.set_xticklabels([labels[p] for p in positions])


def add_legend(axis, columns):
    axis.set_title(axis.get_title(loc="left"), loc="left", pad=30)
    axis.legend(loc="lower left", bbox_to_anchor=(0, 1), ncol=columns,
                borderaxespad=0.3, handlelength=1.6)


def chart_income_vs_expense(table, x_title, period_title):
    labels = list(table.index)
    x = np.arange(len(labels))
    width = 0.4

    figure, axis = plt.subplots(figsize=(8, 3.6))
    axis.bar(x - width / 2, table["Income"], width, label="Income (money in)",
             color=COLOURS["income"], edgecolor=COLOURS["background"], linewidth=1)
    axis.bar(x + width / 2, table["Expense"], width, label="Expense (money out)",
             color=COLOURS["expense"], edgecolor=COLOURS["background"], linewidth=1, hatch="//")

    axis.set_title(f"Bar Graph — Income vs Expenses · {period_title}")
    axis.set_xlabel(x_title)
    axis.set_ylabel(f"Amount ({CURRENCY})")
    axis.yaxis.set_major_formatter(FuncFormatter(money_axis))
    axis.grid(axis="x", visible=False)
    show_x_labels(axis, labels)
    add_legend(axis, columns=2)
    return save_chart(figure)


def chart_trend(table, x_title, period_title):
    labels = list(table.index)
    x = np.arange(len(labels))

    figure, axis = plt.subplots(figsize=(8, 3.6))
    marker_every = max(1, len(labels) // 12)
    axis.plot(x, table["Income"].cumsum(), color=COLOURS["income"], linewidth=2, marker="o",
              markersize=4, markevery=marker_every, label="Total earned")
    axis.plot(x, table["Expense"].cumsum(), color=COLOURS["expense"], linewidth=2, marker="s",
              markersize=4, markevery=marker_every, label="Total spent")
    axis.plot(x, table["Net"].cumsum(), color=COLOURS["net"], linewidth=1.6, linestyle="--",
              label="Left over (earned − spent)")
    axis.axhline(0, color=COLOURS["muted"], linewidth=0.8)

    axis.set_title(f"Line Graph — Financial Trend · {period_title}")
    axis.set_xlabel(x_title)
    axis.set_ylabel(f"Running total ({CURRENCY})")
    axis.yaxis.set_major_formatter(FuncFormatter(money_axis))
    show_x_labels(axis, labels)
    add_legend(axis, columns=3)
    return save_chart(figure)


def chart_expense_distribution(expense_rows, period_title):
    by_name = totals_by_name(expense_rows, max_items=8)

    figure, axis = plt.subplots(figsize=(8, max(2.4, 0.42 * len(by_name) + 1.2)))
    bars = axis.barh(by_name.index, by_name.values, color=COLOURS["expense"], height=0.6)
    total = by_name.sum()
    for bar, value in zip(bars, by_name.values):
        axis.text(bar.get_width(), bar.get_y() + bar.get_height() / 2,
                  f"  {format_money(value)} ({value / total:.0%})",
                  va="center", fontsize=8.5, color=COLOURS["text"])

    axis.set_title(f"Horizontal Bar Graph — Spending by Name · {period_title}")
    axis.set_xlabel(f"Amount spent ({CURRENCY})")
    axis.xaxis.set_major_formatter(FuncFormatter(money_axis))
    axis.grid(axis="y", visible=False)
    axis.set_xlim(0, by_name.max() * 1.45)
    return save_chart(figure)


def chart_expense_histogram(expense_rows, period_title):
    amounts = np.array(expense_rows["amount"].tolist())
    number_of_bins = int(min(12, max(4, np.sqrt(len(amounts)) * 2)))
    average = np.mean(amounts)
    percentile_75 = np.percentile(amounts, 75)

    figure, axis = plt.subplots(figsize=(8, 3.6))
    axis.hist(amounts, bins=number_of_bins, color=COLOURS["expense"],
              edgecolor=COLOURS["background"], linewidth=1.5, label="Number of expenses")
    axis.axvline(average, color=COLOURS["net"], linestyle="--", linewidth=1.5,
                 label=f"Average ({format_money(average)})")
    axis.axvline(percentile_75, color=COLOURS["accent"], linestyle=":", linewidth=2,
                 label=f"75th percentile ({format_money(percentile_75)})")

    axis.set_title(f"Histogram — Expense Size Distribution · {period_title}")
    axis.set_xlabel(f"Expense amount ({CURRENCY})")
    axis.set_ylabel("Number of expenses")
    axis.xaxis.set_major_formatter(FuncFormatter(money_axis))
    axis.yaxis.get_major_locator().set_params(integer=True)
    axis.grid(axis="x", visible=False)
    add_legend(axis, columns=3)
    return save_chart(figure)


def percent_label(percent):
    if percent >= 4:
        return f"{percent:.0f}%"
    return ""


def chart_pie(values, colours, title):
    figure, axis = plt.subplots(figsize=(4.4, 4.2))
    slices, _, _ = axis.pie(
        values, colors=colours, startangle=90, counterclock=False, pctdistance=1.17,
        autopct=percent_label,
        wedgeprops={"edgecolor": COLOURS["background"], "linewidth": 2},
        textprops={"color": COLOURS["text"], "fontsize": 9, "fontweight": "bold"},
    )
    axis.set_title(title)
    labels = []
    for name, value in values.items():
        labels.append(f"{name}: {format_money(value)}")
    axis.legend(slices, labels, loc="upper center", bbox_to_anchor=(0.5, 0.02))
    return save_chart(figure)


def chart_spent_vs_left(income, expense, period_title):
    if expense <= income:
        parts = [("Spent", expense, COLOURS["expense"]),
                 ("Left over", income - expense, COLOURS["income"])]
        title = f"Pie Chart — Income Spent vs Left Over\n{period_title}"
    else:
        parts = [("Paid from income", income, COLOURS["expense"]),
                 ("Overspent", expense - income, COLOURS["overspent"])]
        title = f"Pie Chart — Spending Above Income\n{period_title}"

    names = []
    amounts = []
    colours = []
    for name, amount, colour in parts:
        if amount > 0:
            names.append(name)
            amounts.append(amount)
            colours.append(colour)
    return chart_pie(pd.Series(amounts, index=names), colours, title)


def chart_share_by_name(rows, title):
    by_name = totals_by_name(rows, max_items=6)[::-1]
    palette = [COLOURS["accent"]] + COLOURS["pie"]
    colours = []
    for position, name in enumerate(by_name.index):
        if name == "Others":
            colours.append(COLOURS["muted"])
        else:
            colours.append(palette[position])
    return chart_pie(by_name, colours, title)


def build_analytics(rows, period, start_date, end_date, period_title, monthly_rows):
    if not rows:
        return None

    df = make_dataframe(rows, period)
    income_rows = df[df["transaction_type"] == "income"]
    expense_rows = df[df["transaction_type"] == "expense"]

    labels = get_bucket_labels(period, end_date)
    table = make_bucket_table(income_rows, expense_rows, labels, period)
    x_title = X_AXIS_TITLES[period]
    summary = summarise(df, expense_rows, start_date, end_date)
    has_income = len(income_rows) > 0
    has_expenses = len(expense_rows) > 0

    charts = {
        "comparison": chart_income_vs_expense(table, x_title, period_title),
        "trend": chart_trend(table, x_title, period_title),
        "spent_vs_left": None,
        "expense_share": None,
        "income_share": None,
        "distribution": None,
        "histogram": None,
    }
    if has_income:
        charts["spent_vs_left"] = chart_spent_vs_left(summary["income"], summary["expense"], period_title)
        charts["income_share"] = chart_share_by_name(income_rows, f"Pie Chart — Income Sources\n{period_title}")
    if has_expenses:
        charts["expense_share"] = chart_share_by_name(expense_rows, f"Pie Chart — Expense Distribution\n{period_title}")
        charts["distribution"] = chart_expense_distribution(expense_rows, period_title)
    if len(expense_rows) >= MIN_EXPENSES_FOR_HISTOGRAM:
        charts["histogram"] = chart_expense_histogram(expense_rows, period_title)

    return {
        "summary": summary,
        "charts": charts,
        "top_expenses": get_top_expenses(expense_rows),
        "breakdown": get_monthly_breakdown_rows(monthly_rows) if monthly_rows else get_breakdown_rows(table),
        "min_expenses_for_histogram": MIN_EXPENSES_FOR_HISTOGRAM,
    }


def make_export_csv(rows):
    df = pd.DataFrame(rows)
    df["amount"] = df["amount"].astype(float).round(2)
    df["transaction_type"] = df["transaction_type"].str.capitalize()
    df["transaction_date"] = pd.to_datetime(df["transaction_date"]).dt.strftime("%Y-%m-%d")
    df["transaction_time"] = [time.strftime("%H:%M") for time in df["transaction_time"]]
    df["description"] = df["description"].fillna("")
    df = df.rename(columns=EXPORT_COLUMN_NAMES)

    return "\ufeff" + df.to_csv(index=False)


def read_import_csv(csv_text):
    try:
        df = pd.read_csv(io.StringIO(csv_text), dtype=str, keep_default_na=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError):
        raise ValueError("The file could not be read. Every row must have the same columns as the heading row.")

    headings = []
    for column in df.columns:
        heading = column.strip().lower().replace(" ", "_")
        headings.append(OTHER_HEADINGS.get(heading, heading))
    df.columns = headings

    allowed = REQUIRED_IMPORT_COLUMNS + OPTIONAL_IMPORT_COLUMNS + ["transaction_id"]
    missing = [column for column in REQUIRED_IMPORT_COLUMNS if column not in df.columns]
    unexpected = [column for column in df.columns if column not in allowed]
    if missing or unexpected:
        problems = []
        if missing:
            problems.append("Missing required column(s): " + ", ".join(missing) + ".")
        if unexpected:
            problems.append("Unexpected column(s): " + ", ".join(unexpected) + ".")
        problems.append("The heading row must be: " + ", ".join(REQUIRED_IMPORT_COLUMNS + OPTIONAL_IMPORT_COLUMNS)
                        + ". Download the template to see the exact format.")
        raise ValueError("\n".join(problems))
    if len(df) == 0:
        raise ValueError("The file has no records.")
    if len(df) > MAX_IMPORT_ROWS:
        raise ValueError(f"Please import at most {MAX_IMPORT_ROWS} records at a time.")

    if "transaction_time" not in df.columns:
        df["transaction_time"] = ""
    if "description" not in df.columns:
        df["description"] = ""
    df = df.fillna("")

    names = df["transaction_name"].str.strip()
    types = df["transaction_type"].str.strip().str.lower()
    amount_text = df["amount"].str.replace(",", "").str.strip()
    amounts = pd.to_numeric(amount_text, errors="coerce")
    date_text = df["transaction_date"].str.strip()
    dates = pd.to_datetime(date_text, format="%Y-%m-%d", errors="coerce")
    time_text = df["transaction_time"].str.strip().replace("", "00:00")
    times = pd.to_datetime(time_text, format="%H:%M", errors="coerce")
    times = times.fillna(pd.to_datetime(time_text, format="%H:%M:%S", errors="coerce"))
    descriptions = df["description"].str.strip()

    bad_number = amounts.isna() & (amount_text != "")
    checks = [
        (names == "", "transaction_name is empty"),
        (names.str.len() > 100, "transaction_name is longer than 100 characters"),
        (amount_text == "", "amount is empty"),
        (bad_number, "amount is not a valid number"),
        (amounts <= 0, "amount must be greater than zero"),
        (amounts > MAX_AMOUNT, "amount is too large"),
        ((amounts - amounts.round(2)).abs() > 0.000001, "amount has more than 2 decimal places"),
        (types == "", "transaction_type is empty"),
        ((types != "") & ~types.isin(["income", "expense"]), "transaction_type must be income or expense"),
        (date_text == "", "transaction_date is empty"),
        (dates.isna() & (date_text != ""), "transaction_date must be a real date written as YYYY-MM-DD"),
        ((dates.dt.year < 1900) | (dates.dt.year > 2100), "transaction_date must be between 1900 and 2100"),
        (times.isna(), "transaction_time must be a real time written as HH:MM"),
        (descriptions.str.len() > 500, "description is longer than 500 characters"),
    ]

    problems = []
    for bad_rows, message in checks:
        for position in df.index[bad_rows]:
            problems.append((position + 1, message))
    if problems:
        problems.sort()
        lines = [f"{len(problems)} problem(s) found, so nothing was imported. Please correct the file and upload it again:"]
        for record_number, message in problems[:8]:
            lines.append(f"Record {record_number}: {message}.")
        if len(problems) > 8:
            lines.append(f"...and {len(problems) - 8} more.")
        raise ValueError("\n".join(lines))

    clean = pd.DataFrame({"name": names, "amount": amounts, "type": types, "date": dates,
                          "time": times, "description": descriptions})
    duplicate_count = int(clean.duplicated().sum())
    clean = clean.drop_duplicates()

    records = []
    for index, row in clean.iterrows():
        records.append((row["name"], float(row["amount"]), row["type"],
                        row["date"].date(), row["time"].time(), row["description"]))
    return records, duplicate_count
