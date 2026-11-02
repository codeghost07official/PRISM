"""
PRISM - Academic File 2 of 2: DATA ANALYSIS (Pandas, NumPy, Matplotlib)
=======================================================================

This file turns the rows that come from the database (see database.py) into
summaries, tables, charts and CSV files.

CBSE Class XII, Unit 1 - "Data Handling using Pandas and Data Visualization"
---------------------------------------------------------------------------
    Series      - created from a dictionary, an ndarray and a scalar value;
                  mathematical operations; head() / tail(); indexing & slicing
    DataFrame   - created from a list of dictionaries and from a dictionary of
                  Series; reading a CSV file; iterating with iterrows();
                  adding, selecting, deleting and renaming columns; adding
                  rows; Boolean indexing; exporting to CSV
    Matplotlib  - line plot, bar graph, histogram; title, axis labels, legend;
                  saving a plot (savefig). Pie charts are an extra beyond the
                  syllabus, added because they are easy for anyone to read.

CBSE Class XI - Python basics (lists, dictionaries, loops, if/elif/else,
functions) and NumPy (creating arrays from lists, np.where, np.percentile).

Matplotlib charts are saved into memory (not onto the disk) and sent to the
web page as text ("base64"), so no image files pile up in the project folder.
"""

import base64
import calendar
import io
from datetime import date

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")  # draw charts without a screen (needed on a web server)
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter


# ---------------------------------------------------------------------------
# 1. SETTINGS
# ---------------------------------------------------------------------------

CURRENCY = "₹"

# Chart colours (chosen to match PRISM's black-and-green interface and to stay
# distinguishable for colour-blind readers - green and orange, plus different
# marker shapes and a legend, so colour is never the only clue).
INCOME_COLOUR = "#178f5f"
EXPENSE_COLOUR = "#e0904f"
NET_COLOUR = "#d4dbd7"
OVERSPENT_COLOUR = "#c9485b"
BACKGROUND = "#0c0f0e"
TEXT_COLOUR = "#c3cbc7"
MUTED_COLOUR = "#7d8783"
GRID_COLOUR = "#1f2523"
PIE_COLOURS = [INCOME_COLOUR, EXPENSE_COLOUR, "#6f8cf0", "#c9b23f", "#b565a8", "#3fb0c0"]

plt.rcParams.update({
    "figure.facecolor": BACKGROUND,
    "axes.facecolor": BACKGROUND,
    "axes.edgecolor": GRID_COLOUR,
    "axes.labelcolor": TEXT_COLOUR,
    "axes.titlecolor": "#eef2f0",
    "axes.titlesize": 12,
    "axes.titleweight": "semibold",
    "axes.titlelocation": "left",
    "axes.titlepad": 12,
    "axes.labelsize": 9.5,
    "axes.grid": True,
    "axes.axisbelow": True,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "grid.color": GRID_COLOUR,
    "grid.linewidth": 0.8,
    "xtick.color": MUTED_COLOUR,
    "ytick.color": MUTED_COLOUR,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "legend.frameon": False,
    "legend.fontsize": 9,
    "legend.labelcolor": TEXT_COLOUR,
})

# Column names used inside PRISM -> friendly names for CSV files.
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
MIN_EXPENSES_FOR_HISTOGRAM = 5  # fewer than this would not make a meaningful chart
X_AXIS_TITLES = {"day": "Hour of the day", "month": "Day of the month", "year": "Month"}


def format_money(value, show_plus=False):
    """1234567.5 -> '₹12,34,567.50' (Indian digit grouping)."""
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


# ---------------------------------------------------------------------------
# 2. TIME PERIODS (Day / Month / Year)
# ---------------------------------------------------------------------------

def get_period_dates(period, reference_date):
    """Return (start_date, end_date, title) for the chosen period.

    period is "day", "month" or "year"; reference_date is any date inside it.
    """
    year, month = reference_date.year, reference_date.month
    if period == "day":
        return reference_date, reference_date, reference_date.strftime("%d %B %Y")
    if period == "year":
        return date(year, 1, 1), date(year, 12, 31), str(year)
    days_in_month = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, days_in_month), reference_date.strftime("%B %Y")


def get_bucket_labels(period, end_date):
    """The x-axis labels for the charts, as a Python list.

    day   -> 24 hours   ["00:00", "01:00", ... "23:00"]
    month -> every day  ["1", "2", ... "31"]
    year  -> 12 months  ["Jan", "Feb", ... "Dec"]
    """
    if period == "day":
        return [f"{hour:02d}:00" for hour in range(24)]
    if period == "year":
        return [calendar.month_abbr[month] for month in range(1, 13)]
    return [str(day) for day in range(1, end_date.day + 1)]


# ---------------------------------------------------------------------------
# 3. BUILDING THE DATAFRAME
# ---------------------------------------------------------------------------

def make_dataframe(rows, period):
    """Create a DataFrame from a LIST OF DICTIONARIES (the database rows).

    Also ADDS two new columns:
        signed_amount - income stays positive, expense becomes negative
        bucket        - which chart position the record belongs to
                        (its hour, day or month, depending on the period)
    """
    df = pd.DataFrame(rows)

    # The database returns money as Decimal; Pandas works best with float.
    df["amount"] = df["amount"].astype(float)
    df["transaction_date"] = pd.to_datetime(df["transaction_date"])

    # np.where works like an if/else on a whole column at once.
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
    """Income, expense and net for every bucket (hour / day / month).

    Shows three ways of making a Series and one way of making a DataFrame:
      * Series from a SCALAR value  -> a row of zeros for every bucket
      * Series maths                -> zeros + grouped totals (fill_value=0)
      * DataFrame from a DICTIONARY OF SERIES
    """
    first_bucket = 0 if period == "day" else 1
    zeros = pd.Series(0.0, index=range(first_bucket, first_bucket + len(labels)))

    table = pd.DataFrame({
        "Income": zeros.add(income_rows.groupby("bucket")["amount"].sum(), fill_value=0),
        "Expense": zeros.add(expense_rows.groupby("bucket")["amount"].sum(), fill_value=0),
    })
    table["Net"] = table["Income"] - table["Expense"]   # Series subtraction
    table.index = labels                                # relabel rows (0,1,.. -> "Jan",..)
    return table


def totals_by_name(rows, max_items):
    """Total amount for each transaction name, smallest first.

    If there are too many names, the smaller ones are joined into one
    'Others' row so the chart stays easy to read.
    """
    names = rows["transaction_name"].str.strip().str.title()
    by_name = rows.groupby(names)["amount"].sum().sort_values()
    if len(by_name) > max_items:
        # tail() of an ascending Series = the biggest values.
        others_total = by_name.iloc[:-(max_items - 1)].sum()
        by_name = pd.concat([pd.Series({"Others": others_total}), by_name.tail(max_items - 1)])
    return by_name


# ---------------------------------------------------------------------------
# 4. SUMMARY NUMBERS
# ---------------------------------------------------------------------------

def summarise(df, expense_rows, start_date, end_date):
    """Key figures for the selected period, returned as a dictionary."""
    totals = df.groupby("transaction_type")["amount"].sum()
    # Series from a DICTIONARY - .get() gives 0 if a type has no records yet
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
        # Series from an ndarray, then Boolean indexing: which expenses are
        # above the 75th percentile (the "big" expenses of this period)?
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
    """The biggest single expenses: sort, then head()."""
    biggest = expense_rows.sort_values("amount", ascending=False).head(how_many)

    result = []
    for index, row in biggest.iterrows():               # iterating through a DataFrame
        result.append({
            "name": row["transaction_name"],
            "amount": row["amount"],
            "date": row["transaction_date"].date(),
        })
    return result


def get_breakdown_rows(table):
    """Turn the bucket table into rows for the 'Breakdown' table on the page.

    Boolean indexing keeps only the rows that had any activity, then a
    'Total' row is ADDED with .loc.
    """
    active = table[(table["Income"] > 0) | (table["Expense"] > 0)].copy()
    active.loc["Total"] = active.sum()
    return [{"label": label, "income": row["Income"], "expense": row["Expense"],
             "net": row["Net"]} for label, row in active.iterrows()]


def get_monthly_breakdown_rows(monthly_rows):
    """Same shape as get_breakdown_rows(), but for the Year view, built from the
    SQL monthly summary (database.get_monthly_summary)."""
    monthly = pd.DataFrame(monthly_rows)
    monthly = monthly.rename(columns={"month_name": "label"})        # rename a column
    monthly = monthly.drop(columns=["month_number"])                 # delete a column
    monthly["income"] = monthly["income"].astype(float)
    monthly["expense"] = monthly["expense"].astype(float)
    monthly["net"] = monthly["income"] - monthly["expense"]          # add a column
    rows = monthly.to_dict("records")
    rows.append({"label": "Total", "income": monthly["income"].sum(),
                 "expense": monthly["expense"].sum(), "net": monthly["net"].sum()})
    return rows


# ---------------------------------------------------------------------------
# 5. CHARTS (Matplotlib)
# ---------------------------------------------------------------------------

def money_axis(value, position):
    """Axis tick formatter: 1500 -> '₹1.5K', 250000 -> '₹2.5L' (Indian style)."""
    if abs(value) >= 100000:
        return f"{CURRENCY}{value / 100000:g}L"
    if abs(value) >= 1000:
        return f"{CURRENCY}{value / 1000:g}K"
    return f"{CURRENCY}{value:g}"


def save_chart(figure):
    """SAVE the plot as a PNG image in memory and return it as a data URI
    that an <img> tag can display directly."""
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=130, bbox_inches="tight")
    plt.close(figure)  # free the memory used by the figure
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return "data:image/png;base64," + encoded


def show_x_labels(axis, labels):
    """Show at most 12 x labels: when there are more, only every n-th one."""
    step = int(np.ceil(len(labels) / 12))
    positions = np.arange(0, len(labels), step)
    axis.set_xticks(positions)
    axis.set_xticklabels([labels[p] for p in positions])


def add_legend(axis, columns):
    """LEGEND placed in its own row between the title and the plot,
    so it never hides any data."""
    axis.set_title(axis.get_title(loc="left"), loc="left", pad=30)  # make room under the title
    axis.legend(loc="lower left", bbox_to_anchor=(0, 1), ncol=columns,
                borderaxespad=0.3, handlelength=1.6)


def chart_income_vs_expense(table, x_title, period_title):
    """BAR GRAPH - income and expense side by side for every hour/day/month."""
    labels = list(table.index)
    x = np.arange(len(labels))
    width = 0.4

    figure, axis = plt.subplots(figsize=(8, 3.6))
    axis.bar(x - width / 2, table["Income"], width, label="Income (money in)",
             color=INCOME_COLOUR, edgecolor=BACKGROUND, linewidth=1)
    axis.bar(x + width / 2, table["Expense"], width, label="Expense (money out)",
             color=EXPENSE_COLOUR, edgecolor=BACKGROUND, linewidth=1, hatch="//")

    axis.set_title(f"Money in vs money out · {period_title}")
    axis.set_xlabel(x_title)
    axis.set_ylabel(f"Amount ({CURRENCY})")
    axis.yaxis.set_major_formatter(FuncFormatter(money_axis))
    axis.grid(axis="x", visible=False)
    show_x_labels(axis, labels)
    add_legend(axis, columns=2)
    return save_chart(figure)


def chart_trend(table, x_title, period_title):
    """LINE PLOT - running (cumulative) income, expense and balance."""
    labels = list(table.index)
    x = np.arange(len(labels))

    figure, axis = plt.subplots(figsize=(8, 3.6))
    marker_every = max(1, len(labels) // 12)
    axis.plot(x, table["Income"].cumsum(), color=INCOME_COLOUR, linewidth=2, marker="o",
              markersize=4, markevery=marker_every, label="Total earned")
    axis.plot(x, table["Expense"].cumsum(), color=EXPENSE_COLOUR, linewidth=2, marker="s",
              markersize=4, markevery=marker_every, label="Total spent")
    axis.plot(x, table["Net"].cumsum(), color=NET_COLOUR, linewidth=1.6, linestyle="--",
              label="Left over (earned − spent)")
    axis.axhline(0, color=MUTED_COLOUR, linewidth=0.8)

    axis.set_title(f"How your money added up over time · {period_title}")
    axis.set_xlabel(x_title)
    axis.set_ylabel(f"Running total ({CURRENCY})")
    axis.yaxis.set_major_formatter(FuncFormatter(money_axis))
    show_x_labels(axis, labels)
    add_legend(axis, columns=3)
    return save_chart(figure)


def chart_expense_distribution(expense_rows, period_title):
    """HORIZONTAL BAR GRAPH - where the money went, grouped by expense name."""
    by_name = totals_by_name(expense_rows, max_items=8)

    figure, axis = plt.subplots(figsize=(8, max(2.4, 0.42 * len(by_name) + 1.2)))
    bars = axis.barh(by_name.index, by_name.values, color=EXPENSE_COLOUR, height=0.6)
    total = by_name.sum()
    for bar, value in zip(bars, by_name.values):
        axis.text(bar.get_width(), bar.get_y() + bar.get_height() / 2,
                  f"  {format_money(value)} ({value / total:.0%})",
                  va="center", fontsize=8.5, color=TEXT_COLOUR)

    axis.set_title(f"Spending by name · {period_title}")
    axis.set_xlabel(f"Amount spent ({CURRENCY})")
    axis.xaxis.set_major_formatter(FuncFormatter(money_axis))
    axis.grid(axis="y", visible=False)
    axis.set_xlim(0, by_name.max() * 1.45)  # leave room for the value labels
    return save_chart(figure)


def chart_expense_histogram(expense_rows, period_title):
    """HISTOGRAM - how many expenses fall in each amount range."""
    amounts = np.array(expense_rows["amount"].tolist())
    number_of_bins = int(min(12, max(4, np.sqrt(len(amounts)) * 2)))
    average = np.mean(amounts)
    percentile_75 = np.percentile(amounts, 75)

    figure, axis = plt.subplots(figsize=(8, 3.6))
    axis.hist(amounts, bins=number_of_bins, color=EXPENSE_COLOUR,
              edgecolor=BACKGROUND, linewidth=1.5, label="Number of expenses")
    axis.axvline(average, color=NET_COLOUR, linestyle="--", linewidth=1.5,
                 label=f"Average ({format_money(average)})")
    axis.axvline(percentile_75, color=INCOME_COLOUR, linestyle=":", linewidth=2,
                 label=f"75th percentile ({format_money(percentile_75)})")

    axis.set_title(f"How big your expenses usually are · {period_title}")
    axis.set_xlabel(f"Expense amount ({CURRENCY})")
    axis.set_ylabel("Number of expenses")
    axis.xaxis.set_major_formatter(FuncFormatter(money_axis))
    axis.yaxis.get_major_locator().set_params(integer=True)
    axis.grid(axis="x", visible=False)
    add_legend(axis, columns=3)
    return save_chart(figure)


def chart_pie(values, colours, title):
    """PIE CHART - each slice shows a part's share of the whole.

    values is a Series (slice name -> amount). The percentage is written on each
    slice, and the legend gives the name and the exact amount.
    """
    figure, axis = plt.subplots(figsize=(4, 3.8))
    slices, _, _ = axis.pie(
        values, colors=colours, startangle=90, counterclock=False, pctdistance=0.7,
        autopct=lambda percent: f"{percent:.0f}%" if percent >= 4 else "",
        wedgeprops={"edgecolor": BACKGROUND, "linewidth": 2},
        textprops={"color": "#050606", "fontsize": 9, "fontweight": "bold"},
    )
    axis.set_title(title)
    axis.legend(slices, [f"{name}: {format_money(value)}" for name, value in values.items()],
                loc="upper center", bbox_to_anchor=(0.5, 0.02))
    return save_chart(figure)


def chart_spent_vs_left(income, expense, period_title):
    """PIE CHART - how much of the income was spent, or how far spending went over it."""
    if expense <= income:
        values = pd.Series({"Spent": expense, "Left over": income - expense})
        colours = [EXPENSE_COLOUR, INCOME_COLOUR]
        title = f"What happened to your income\n{period_title}"
    else:
        values = pd.Series({"Paid from income": income, "Overspent": expense - income})
        colours = [EXPENSE_COLOUR, OVERSPENT_COLOUR]
        title = f"You spent more than you earned\n{period_title}"
    keep = values > 0   # Boolean indexing: an empty slice is not drawn
    return chart_pie(values[keep], list(np.array(colours)[keep]), title)


def chart_share_by_name(rows, title):
    """PIE CHART - the largest names, biggest slice first, with the rest in 'Others'."""
    by_name = totals_by_name(rows, max_items=6)[::-1]
    colours = [MUTED_COLOUR if name == "Others" else colour
               for name, colour in zip(by_name.index, PIE_COLOURS)]
    return chart_pie(by_name, colours, title)


# ---------------------------------------------------------------------------
# 6. EVERYTHING THE DASHBOARD NEEDS, IN ONE CALL
# ---------------------------------------------------------------------------

def build_analytics(rows, period, start_date, end_date, period_title, monthly_rows):
    """Return a dictionary with the summary, charts and tables for one period,
    or None if there are no records.

    If a chart does not have enough real data, its value is None and the page
    shows a short explanation instead of an empty or invented chart.
    """
    if not rows:
        return None

    df = make_dataframe(rows, period)
    # Boolean indexing picks only the income rows / only the expense rows.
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
        charts["income_share"] = chart_share_by_name(income_rows, f"Where your money came from\n{period_title}")
    if has_expenses:
        charts["expense_share"] = chart_share_by_name(expense_rows, f"Where your money went\n{period_title}")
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


# ---------------------------------------------------------------------------
# 7. CSV EXPORT AND IMPORT
# ---------------------------------------------------------------------------

def make_export_csv(rows):
    """EXPORT records to CSV text using Pandas.

    RENAMES the columns to friendly headings and formats the date and time so
    spreadsheets read them correctly.
    """
    df = pd.DataFrame(rows)
    df["amount"] = df["amount"].astype(float).round(2)
    df["transaction_type"] = df["transaction_type"].str.capitalize()
    df["transaction_date"] = pd.to_datetime(df["transaction_date"]).dt.strftime("%Y-%m-%d")
    df["transaction_time"] = [time.strftime("%H:%M") for time in df["transaction_time"]]
    df["description"] = df["description"].fillna("")
    df = df.rename(columns=EXPORT_COLUMN_NAMES)

    # "﻿" (a byte-order mark) helps Microsoft Excel open the file as UTF-8.
    return "﻿" + df.to_csv(index=False)


def read_import_csv(file):
    """IMPORT records from a CSV file (for example, one exported by PRISM).

    Required columns: Name, Amount, Type, Date (YYYY-MM-DD)
    Optional columns: Time (HH:MM), Description

    Returns (records, skipped_count). Raises ValueError with a message the
    user can understand if the file cannot be used at all.
    """
    try:
        df = pd.read_csv(file, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError):
        raise ValueError("The file could not be read. Please upload a valid CSV file.")

    df.columns = [column.strip().title() for column in df.columns]
    missing = [column for column in ["Name", "Amount", "Type", "Date"] if column not in df.columns]
    if missing:
        raise ValueError("Missing column(s): " + ", ".join(missing) + ".")
    if len(df) == 0:
        raise ValueError("The file has no records.")
    if len(df) > MAX_IMPORT_ROWS:
        raise ValueError(f"Please import at most {MAX_IMPORT_ROWS} records at a time.")

    if "Time" not in df.columns:
        df["Time"] = "00:00"
    if "Description" not in df.columns:
        df["Description"] = ""
    total_rows = len(df)

    # Clean every column
    df["Name"] = df["Name"].str.strip()
    df["Type"] = df["Type"].str.strip().str.lower()
    df["Amount"] = pd.to_numeric(df["Amount"].str.replace(",", "").str.strip(), errors="coerce").round(2)
    df["Date"] = pd.to_datetime(df["Date"].str.strip(), format="%Y-%m-%d", errors="coerce")
    df["Time"] = pd.to_datetime(df["Time"].str.strip().replace("", "00:00").str[:5],
                                format="%H:%M", errors="coerce")
    df["Description"] = df["Description"].str.strip().str[:500]

    # BOOLEAN INDEXING keeps only the valid rows
    valid = (
        (df["Name"].str.len() > 0) & (df["Name"].str.len() <= 100)
        & df["Type"].isin(["income", "expense"])
        & (df["Amount"] > 0) & (df["Amount"] < 10_000_000_000)
        & df["Date"].notna() & df["Time"].notna()
    )
    df = df[valid].drop_duplicates(subset=["Name", "Amount", "Type", "Date", "Time", "Description"])

    records = []
    for index, row in df.iterrows():
        records.append((row["Name"], float(row["Amount"]), row["Type"],
                        row["Date"].date(), row["Time"].time(), row["Description"]))
    return records, total_rows - len(records)
