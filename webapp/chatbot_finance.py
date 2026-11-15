"""
J.L. FinCore web layer - the chatbot's view of a user's money (beyond the CBSE syllabus).

The model never sees the database. It can only ask for one of the fixed, read-only
reports below, and every report is worked out here from the signed-in user's own
records, so the numbers it quotes are calculated rather than guessed.
"""

import calendar
import os
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from core import database

MAX_LIST = 25
CATEGORY_NOTE = ("Transactions have free-text names, not categories. Totals are grouped by name, "
                 "so any wider grouping is an interpretation.")

TOOLS = [
    {"type": "function", "name": "get_period_summary",
     "description": "Income, expenses, net, counts, daily average, largest expense and top expense names between two dates.",
     "parameters": {"type": "object", "properties": {
         "start_date": {"type": "string", "description": "YYYY-MM-DD"},
         "end_date": {"type": "string", "description": "YYYY-MM-DD"}}, "required": ["start_date", "end_date"]}},
    {"type": "function", "name": "compare_periods",
     "description": "Compare income and expenses of two date ranges, including which expense names changed the most.",
     "parameters": {"type": "object", "properties": {
         "first_start": {"type": "string", "description": "YYYY-MM-DD, the earlier period"},
         "first_end": {"type": "string"}, "second_start": {"type": "string", "description": "YYYY-MM-DD, the later period"},
         "second_end": {"type": "string"}}, "required": ["first_start", "first_end", "second_start", "second_end"]}},
    {"type": "function", "name": "get_largest_transactions",
     "description": "The largest individual records of one type between two dates.",
     "parameters": {"type": "object", "properties": {
         "start_date": {"type": "string"}, "end_date": {"type": "string"},
         "transaction_type": {"type": "string", "enum": ["income", "expense"]},
         "limit": {"type": "integer"}}, "required": ["start_date", "end_date", "transaction_type"]}},
    {"type": "function", "name": "get_spending_by_name",
     "description": "Total expense for each transaction name between two dates, largest first.",
     "parameters": {"type": "object", "properties": {
         "start_date": {"type": "string"}, "end_date": {"type": "string"},
         "limit": {"type": "integer"}}, "required": ["start_date", "end_date"]}},
    {"type": "function", "name": "find_transactions",
     "description": "Find records whose name or description contains a word, with totals. Dates are optional.",
     "parameters": {"type": "object", "properties": {
         "keyword": {"type": "string"}, "start_date": {"type": "string"}, "end_date": {"type": "string"},
         "limit": {"type": "integer"}}, "required": ["keyword"]}},
    {"type": "function", "name": "get_recurring_expenses",
     "description": "Separate expenses that repeat across different months from those seen in only one month.",
     "parameters": {"type": "object", "properties": {"months": {"type": "integer", "description": "How many recent months to examine, 3 to 24."}}}},
    {"type": "function", "name": "get_monthly_trend",
     "description": "Income, expenses and net for each recent month.",
     "parameters": {"type": "object", "properties": {"months": {"type": "integer", "description": "1 to 24."}}}},
    {"type": "function", "name": "get_savings_capacity",
     "description": "Average monthly income, expenses and surplus across recent complete months, for judging how much could be set aside.",
     "parameters": {"type": "object", "properties": {}}},
]


def today():
    offset = int(os.environ.get("TIMEZONE_OFFSET_MINUTES", "330"))
    return datetime.now(timezone(timedelta(minutes=offset))).date()


def _money(value):
    return round(float(value), 2)


def _parse_date(text, field):
    try:
        value = date.fromisoformat(str(text))
    except ValueError:
        raise ValueError(f"{field} must be a date written as YYYY-MM-DD.")
    if not 1900 <= value.year <= 2100:
        raise ValueError(f"{field} is outside the supported years.")
    return value


def _limit(value, default=10):
    try:
        return max(1, min(int(value), MAX_LIST))
    except (TypeError, ValueError):
        return default


def _month_start(day, months_back=0):
    index = day.year * 12 + day.month - 1 - months_back
    return date(index // 12, index % 12 + 1, 1)


def _month_end(first_day):
    return date(first_day.year, first_day.month, calendar.monthrange(first_day.year, first_day.month)[1])


class FinanceTools:
    """All reports for one user during one reply. The records are read once."""

    def __init__(self, user_id, current_date=None):
        self.user_id = user_id
        self.today = current_date or today()
        self._frame = None

    @property
    def frame(self):
        if self._frame is None:
            rows = database.get_transactions_between(self.user_id, date(1900, 1, 1), date(2100, 12, 31))
            if rows:
                frame = pd.DataFrame(rows)
                frame["amount"] = frame["amount"].astype(float)
                frame["date"] = pd.to_datetime(frame["transaction_date"])
                frame["label"] = frame["transaction_name"].str.strip().str.title()
                frame["description"] = frame["description"].fillna("")
            else:
                frame = pd.DataFrame(columns=["amount", "date", "label", "transaction_name", "transaction_type",
                                              "transaction_time", "description"])
                frame["amount"] = frame["amount"].astype(float)
                frame["date"] = pd.to_datetime(frame["date"])
            self._frame = frame
        return self._frame

    def _between(self, start, end):
        frame = self.frame
        return frame[(frame["date"] >= pd.Timestamp(start)) & (frame["date"] <= pd.Timestamp(end))]

    @staticmethod
    def _expenses(frame):
        return frame[frame["transaction_type"] == "expense"]

    @staticmethod
    def _income(frame):
        return frame[frame["transaction_type"] == "income"]

    def _totals(self, frame):
        income = self._income(frame)["amount"].sum()
        expense = self._expenses(frame)["amount"].sum()
        return {"income": _money(income), "expenses": _money(expense), "net": _money(income - expense),
                "income_records": int(len(self._income(frame))), "expense_records": int(len(self._expenses(frame)))}

    @staticmethod
    def _record(row):
        time_text = row["transaction_time"].strftime("%H:%M") if row["transaction_time"] else ""
        return {"date": row["date"].date().isoformat(), "time": time_text, "name": row["transaction_name"],
                "amount": _money(row["amount"]), "type": row["transaction_type"], "description": row["description"][:120]}

    def coverage(self):
        frame = self.frame
        if frame.empty:
            return {"records": 0, "note": "No transactions have been recorded yet."}
        return {"records": int(len(frame)), "first_date": frame["date"].min().date().isoformat(),
                "last_date": frame["date"].max().date().isoformat()}

    def snapshot(self):
        """A small overview sent with every question. Details come from the reports."""
        this_month = _month_start(self.today)
        last_month = _month_start(self.today, 1)
        return {
            "today": self.today.isoformat(), "currency": "INR", "data_available": self.coverage(),
            "this_month_so_far": self._totals(self._between(this_month, self.today)),
            "last_month": self._totals(self._between(last_month, _month_end(last_month))),
            "all_recorded": self._totals(self.frame),
            "note": "all_recorded.net is recorded income minus recorded expenses. It is not a bank balance.",
        }

    def get_period_summary(self, start_date, end_date):
        start = _parse_date(start_date, "start_date")
        end = _parse_date(end_date, "end_date")
        if start > end:
            raise ValueError("start_date must not be after end_date.")
        frame = self._between(start, end)
        days = (end - start).days + 1
        expenses = self._expenses(frame)
        result = {"period": {"start": start.isoformat(), "end": end.isoformat(), "days": days}, **self._totals(frame),
                  "has_data": not frame.empty, "average_daily_expense": _money(expenses["amount"].sum() / days),
                  "days_with_expenses": int(expenses["date"].nunique())}
        if not expenses.empty:
            result["largest_expense"] = self._record(expenses.loc[expenses["amount"].idxmax()])
            top = expenses.groupby("label")["amount"].agg(["sum", "count"]).sort_values("sum", ascending=False).head(5)
            result["top_expense_names"] = [{"name": name, "total": _money(row["sum"]), "times": int(row["count"])}
                                           for name, row in top.iterrows()]
            result["note"] = CATEGORY_NOTE
        return result

    def compare_periods(self, first_start, first_end, second_start, second_end):
        first = self.get_period_summary(first_start, first_end)
        second = self.get_period_summary(second_start, second_end)
        changes = {}
        for key in ("income", "expenses", "net"):
            difference = second[key] - first[key]
            changes[key] = {"change": _money(difference),
                            "percent": round(difference / first[key] * 100, 1) if first[key] else None}
        by_name = lambda start, end: self._expenses(self._between(_parse_date(start, "date"), _parse_date(end, "date"))).groupby("label")["amount"].sum()
        difference = by_name(second_start, second_end).subtract(by_name(first_start, first_end), fill_value=0)
        biggest = difference.reindex(difference.abs().sort_values(ascending=False).index).head(6)
        return {"first": first, "second": second, "change_from_first_to_second": changes,
                "expense_names_that_changed_most": [{"name": name, "change": _money(value)} for name, value in biggest.items()]}

    def get_largest_transactions(self, start_date, end_date, transaction_type, limit=10):
        if transaction_type not in ("income", "expense"):
            raise ValueError("transaction_type must be income or expense.")
        frame = self._between(_parse_date(start_date, "start_date"), _parse_date(end_date, "end_date"))
        chosen = frame[frame["transaction_type"] == transaction_type].sort_values("amount", ascending=False).head(_limit(limit))
        return {"transaction_type": transaction_type, "records": [self._record(row) for _, row in chosen.iterrows()]}

    def get_spending_by_name(self, start_date, end_date, limit=15):
        frame = self._expenses(self._between(_parse_date(start_date, "start_date"), _parse_date(end_date, "end_date")))
        grouped = frame.groupby("label")["amount"].agg(["sum", "count"]).sort_values("sum", ascending=False)
        total = frame["amount"].sum()
        return {"total_expenses": _money(total), "names_found": int(len(grouped)), "note": CATEGORY_NOTE,
                "by_name": [{"name": name, "total": _money(row["sum"]), "times": int(row["count"]),
                             "share_percent": round(row["sum"] / total * 100, 1)}
                            for name, row in grouped.head(_limit(limit, 15)).iterrows()]}

    def find_transactions(self, keyword, start_date=None, end_date=None, limit=15):
        word = str(keyword).strip().lower()[:60]
        if not word:
            raise ValueError("keyword must not be empty.")
        start = _parse_date(start_date, "start_date") if start_date else date(1900, 1, 1)
        end = _parse_date(end_date, "end_date") if end_date else date(2100, 12, 31)
        frame = self._between(start, end)
        found = frame[frame["transaction_name"].str.lower().str.contains(word, regex=False)
                      | frame["description"].str.lower().str.contains(word, regex=False)]
        newest = found.sort_values("date", ascending=False).head(_limit(limit, 15))
        return {"keyword": word, "matches": int(len(found)), **self._totals(found),
                "records": [self._record(row) for _, row in newest.iterrows()]}

    def get_recurring_expenses(self, months=6):
        try:
            months = max(3, min(int(months), 24))
        except (TypeError, ValueError):
            months = 6
        expenses = self._expenses(self._between(_month_start(self.today, months - 1), self.today)).copy()
        months_with_data = int(self.frame["date"].dt.to_period("M").nunique()) if not self.frame.empty else 0
        expenses["month"] = expenses["date"].dt.to_period("M")
        grouped = expenses.groupby("label").agg(months_seen=("month", "nunique"), times=("amount", "count"),
                                                total=("amount", "sum"), average=("amount", "mean"))
        repeated = grouped[grouped["months_seen"] >= 2].sort_values("total", ascending=False)
        single = grouped[grouped["months_seen"] < 2].sort_values("total", ascending=False)
        result = {
            "months_examined": months, "months_with_any_data": months_with_data,
            "repeating_across_months": [{"name": name, "months_seen": int(row["months_seen"]), "times": int(row["times"]),
                                         "average_amount": _money(row["average"]), "total": _money(row["total"])}
                                        for name, row in repeated.head(MAX_LIST).iterrows()],
            "seen_in_one_month_only": [{"name": name, "times": int(row["times"]), "total": _money(row["total"])}
                                       for name, row in single.head(MAX_LIST).iterrows()],
        }
        if months_with_data < 2:
            result["insufficient_data"] = "Less than two months of records exist, so repeating expenses cannot be identified."
        return result

    def get_monthly_trend(self, months=6):
        try:
            months = max(1, min(int(months), 24))
        except (TypeError, ValueError):
            months = 6
        trend = []
        for back in range(months - 1, -1, -1):
            first_day = _month_start(self.today, back)
            trend.append({"month": first_day.strftime("%Y-%m"), "complete": back > 0,
                          **self._totals(self._between(first_day, _month_end(first_day)))})
        return {"months": trend}

    def get_savings_capacity(self):
        complete = []
        for back in range(1, 4):
            first_day = _month_start(self.today, back)
            frame = self._between(first_day, _month_end(first_day))
            if not frame.empty:
                complete.append(self._totals(frame))
        if not complete:
            return {"insufficient_data": "No complete month of records exists yet, so a safe amount cannot be estimated."}
        income = sum(month["income"] for month in complete) / len(complete)
        expense = sum(month["expenses"] for month in complete) / len(complete)
        return {"complete_months_used": len(complete), "average_monthly_income": _money(income),
                "average_monthly_expenses": _money(expense), "average_monthly_surplus": _money(income - expense),
                "note": "Based only on recorded transactions. Unrecorded income or spending is not included."}

    def run(self, name, arguments):
        """Run one report by name. Anything not listed here cannot be run."""
        allowed = {tool["name"]: tool for tool in TOOLS}
        if name not in allowed:
            return {"error": "That report does not exist."}
        known = allowed[name]["parameters"]["properties"]
        clean = {key: value for key, value in dict(arguments or {}).items() if key in known}
        missing = [key for key in allowed[name]["parameters"].get("required", []) if key not in clean]
        if missing:
            return {"error": "Missing: " + ", ".join(missing)}
        try:
            return getattr(self, name)(**clean)
        except ValueError as problem:
            return {"error": str(problem)}

    def transaction_patterns(self):
        """Repeating expenses, phrased for the memory list as patterns seen in the data."""
        report = self.get_recurring_expenses(6)
        if report.get("insufficient_data"):
            return []
        patterns = []
        for item in report["repeating_across_months"][:8]:
            if item["months_seen"] >= 3:
                patterns.append(f"{item['name']} appears in {item['months_seen']} of the last 6 months, "
                                f"about ₹{item['average_amount']:,.0f} each time.")
        return patterns
