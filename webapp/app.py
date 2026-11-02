"""
PRISM web layer - the Flask application (beyond the CBSE syllabus).

This file only connects web pages to the academic code:
    core/database.py  -> all SQL
    core/analysis.py  -> all Pandas, NumPy and Matplotlib

Run locally:   python -m webapp.app
On Render:     gunicorn webapp.app:app  (see render.yaml)
"""

import logging
import os
import secrets
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from flask import (Flask, Response, abort, flash, redirect, render_template,
                   request, session, url_for)

ROOT = Path(__file__).resolve().parent.parent

load_dotenv(ROOT / ".env")  # read the settings before anything uses them

from core import analysis, database
from webapp.auth import auth, get_csrf_token, login_required, verify_csrf

logger = logging.getLogger("prism")
logging.basicConfig(level=logging.INFO)

app = Flask(__name__,
            template_folder=str(ROOT / "frontend" / "templates"),
            static_folder=str(ROOT / "frontend" / "static"))

secret_key = os.environ.get("SECRET_KEY")
if not secret_key:
    if "RENDER" in os.environ:  # each server process would get a different key and log users out
        raise RuntimeError("Set the SECRET_KEY environment variable in the Render dashboard.")
    logger.warning("SECRET_KEY is not set - using a temporary key (sessions reset on restart).")
    secret_key = secrets.token_hex(32)

app.config.update(
    SECRET_KEY=secret_key,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
    MAX_CONTENT_LENGTH=1 * 1024 * 1024,  # 1 MB upload limit (CSV import)
)
app.register_blueprint(auth)

# Indian Standard Time by default (UTC + 5:30).
TIMEZONE = timezone(timedelta(minutes=int(os.environ.get("TIMEZONE_OFFSET_MINUTES", "330"))))
PAGE_SIZE = 20
MAX_AMOUNT = Decimal("9999999999.99")


def today():
    return datetime.now(TIMEZONE).date()


# ---------------------------------------------------------------------------
# Request hooks, template helpers and error pages
# ---------------------------------------------------------------------------

app.config["SCHEMA_READY"] = False


@app.before_request
def before_each_request():
    verify_csrf()
    if request.endpoint in ("static", "about"):
        return None
    if not os.environ.get("DATABASE_URL", "").strip():
        return error_page(503, "Database not configured",
                          "PRISM is not connected to a database yet. Set DATABASE_URL to your Neon "
                          "connection string (in the .env file, or in the Render dashboard), "
                          "then restart the app.")
    if not app.config["SCHEMA_READY"]:
        database.create_tables()  # CREATE TABLE IF NOT EXISTS - runs once per server start
        app.config["SCHEMA_READY"] = True


@app.after_request
def security_headers(response):
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.endpoint != "static" and "user_id" in session:
        response.headers["Cache-Control"] = "no-store"  # never cache private pages
    return response


app.jinja_env.filters["money"] = analysis.format_money
app.jinja_env.filters["nicedate"] = lambda d: d.strftime("%d %b %Y")
app.jinja_env.filters["hhmm"] = lambda t: t.strftime("%H:%M")
app.jinja_env.globals["csrf_token"] = get_csrf_token


def error_page(code, title, message):
    return render_template("error.html", code=code, title=title, message=message), code


@app.errorhandler(400)
def bad_request(error):
    return error_page(400, "Request could not be processed", error.description)


@app.errorhandler(404)
def not_found(error):
    return error_page(404, "Page not found",
                      "The page or record you are looking for does not exist.")


@app.errorhandler(413)
def too_large(error):
    return error_page(413, "File too large", "Please upload a CSV file smaller than 1 MB.")


@app.errorhandler(psycopg2.Error)
def database_unavailable(error):
    # Details go to the server log only, never to the page.
    if isinstance(error, psycopg2.OperationalError):
        logger.error("Could not connect to the database: %s", str(error).strip())
    else:
        logger.exception("Database error: %s", error)
    return error_page(503, "Service temporarily unavailable",
                      "PRISM could not reach its database. Please try again in a moment.")


@app.errorhandler(500)
def server_error(error):
    return error_page(500, "Something went wrong",
                      "An unexpected error occurred. Please try again.")


# ---------------------------------------------------------------------------
# Helpers for the transaction form
# ---------------------------------------------------------------------------

def read_transaction_form(form):
    """Validate the add/edit form. Returns (clean_values, raw_values, errors)."""
    raw = {field: form.get(field, "").strip() for field in
           ("transaction_type", "transaction_name", "amount",
            "transaction_date", "transaction_time", "description")}
    errors = {}
    clean = dict(raw)

    if raw["transaction_type"] not in ("income", "expense"):
        errors["transaction_type"] = "Choose income or expense."

    if not raw["transaction_name"]:
        errors["transaction_name"] = "Enter a name."
    elif len(raw["transaction_name"]) > 100:
        errors["transaction_name"] = "Keep the name under 100 characters."

    try:
        amount = Decimal(raw["amount"].replace(",", ""))
        if not amount.is_finite() or amount <= 0:
            errors["amount"] = "Enter an amount greater than zero."
        elif amount > MAX_AMOUNT:
            errors["amount"] = "That amount is too large."
        elif amount != amount.quantize(Decimal("0.01")):
            errors["amount"] = "Use at most two decimal places."
        clean["amount"] = amount
    except InvalidOperation:
        errors["amount"] = "Enter a valid number, for example 1250 or 99.50."

    try:
        clean["transaction_date"] = date.fromisoformat(raw["transaction_date"])
        if not 1900 <= clean["transaction_date"].year <= 2100:
            errors["transaction_date"] = "Enter a date between 1900 and 2100."
    except ValueError:
        errors["transaction_date"] = "Enter a valid date."

    try:
        clean["transaction_time"] = time.fromisoformat(raw["transaction_time"][:5])
    except ValueError:
        errors["transaction_time"] = "Enter a valid time."

    if len(raw["description"]) > 500:
        errors["description"] = "Keep the description under 500 characters."

    return clean, raw, errors


def return_to_transactions():
    """After edit/delete, go back to the same filtered page of the table."""
    target = request.form.get("next", "")
    if target.startswith("/transactions") and not target.startswith("//"):
        return redirect(target)
    return redirect(url_for("transactions"))


def render_transactions(add_values=None, add_errors=None, edit_values=None,
                        edit_errors=None, status=200):
    user_id = session["user_id"]
    type_filter = request.args.get("type", "")
    if type_filter not in ("income", "expense"):
        type_filter = ""
    search = request.args.get("q", "").strip()[:100]
    page = max(1, request.args.get("page", 1, type=int))

    total = database.count_transactions(user_id, type_filter, search)
    pages = max(1, -(-total // PAGE_SIZE))  # ceiling division
    page = min(page, pages)
    rows = database.search_transactions(user_id, type_filter, search, PAGE_SIZE, (page - 1) * PAGE_SIZE)
    now = datetime.now(TIMEZONE)
    return render_template(
        "transactions.html",
        rows=rows, total=total, page=page, pages=pages,
        type_filter=type_filter, search=search,
        add_values=add_values or {"transaction_type": "expense",
                                  "transaction_date": now.date().isoformat(),
                                  "transaction_time": now.strftime("%H:%M")},
        add_errors=add_errors or {},
        edit_values=edit_values, edit_errors=edit_errors or {},
    ), status


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@app.route("/")
def home():
    return redirect(url_for("dashboard" if "user_id" in session else "auth.login"))


def read_period_from_request():
    """Read the Day/Month/Year choice and its reference date from the URL."""
    period = request.args.get("period", "month")
    if period not in ("day", "month", "year"):
        period = "month"
    reference = today()
    try:
        if period == "day" and request.args.get("day"):
            reference = date.fromisoformat(request.args["day"])
        elif period == "month" and request.args.get("month"):
            reference = datetime.strptime(request.args["month"], "%Y-%m").date()
        elif period == "year" and request.args.get("year"):
            reference = date(int(request.args["year"]), 1, 1)
    except ValueError:
        flash("That date was not valid, so today's period is shown instead.", "error")
    if not 1900 <= reference.year <= 2100:
        reference = today()
    return period, reference


def neighbour_period(period, reference, step):
    """The previous (step=-1) or next (step=+1) day / month / year."""
    if period == "day":
        new = reference + timedelta(days=step)
        return {"period": "day", "day": new.isoformat()}
    if period == "year":
        return {"period": "year", "year": reference.year + step}
    month_index = reference.year * 12 + reference.month - 1 + step
    return {"period": "month", "month": f"{month_index // 12:04d}-{month_index % 12 + 1:02d}"}


@app.route("/dashboard")
@login_required
def dashboard():
    """The page itself. The analytics section loads separately (see below), so
    the totals and recent records appear without waiting for the charts."""
    user_id = session["user_id"]
    totals = {"income": 0, "expense": 0, "income_count": 0, "expense_count": 0}
    for row in database.get_totals_by_type(user_id):
        kind = row["transaction_type"]
        totals[kind] = row["total"]
        totals[kind + "_count"] = row["entries"]
        totals[kind + "_average"] = row["average"]
        totals[kind + "_largest"] = row["largest"]
    totals["balance"] = totals["income"] - totals["expense"]
    totals["spent_ratio"] = (float(totals["expense"]) / float(totals["income"]) * 100
                             if totals["income"] else None)

    return render_template(
        "dashboard.html",
        totals=totals,
        recent=database.get_recent_transactions(user_id, 6),
        overview=database.get_account_overview(user_id),
    )


@app.route("/dashboard/analytics")
@login_required
def dashboard_analytics():
    """Only the analytics section, for one Day / Month / Year."""
    user_id = session["user_id"]
    period, reference = read_period_from_request()
    start, end, period_title = analysis.get_period_dates(period, reference)

    rows = database.get_transactions_between(user_id, start, end)
    monthly_rows = database.get_monthly_summary(user_id, reference.year) if period == "year" and rows else None
    return render_template(
        "_analytics.html",
        period=period, reference=reference, period_title=period_title, start=start, end=end,
        analytics=analysis.build_analytics(rows, period, start, end, period_title, monthly_rows),
        recurring=database.get_recurring_expenses(user_id, start, end) if rows else [],
        previous_link=url_for("dashboard", **neighbour_period(period, reference, -1)),
        next_link=url_for("dashboard", **neighbour_period(period, reference, 1)),
        is_current=(start <= today() <= end),
        today_link=url_for("dashboard", period=period),
    )


@app.route("/transactions")
@login_required
def transactions():
    return render_transactions()


@app.route("/transactions/add", methods=["POST"])
@login_required
def add_transaction():
    clean, raw, errors = read_transaction_form(request.form)
    if errors:
        flash("Please correct the highlighted fields.", "error")
        return render_transactions(add_values=raw, add_errors=errors, status=400)

    database.add_transaction(session["user_id"], **clean)
    flash(f"{clean['transaction_type'].capitalize()} “{clean['transaction_name']}” "
          f"of {analysis.format_money(clean['amount'])} added.", "success")
    return redirect(url_for("transactions"))


@app.route("/transactions/<int:transaction_id>/edit", methods=["POST"])
@login_required
def edit_transaction(transaction_id):
    clean, raw, errors = read_transaction_form(request.form)
    if errors:
        flash("The changes were not saved. Please correct the highlighted fields.", "error")
        raw["transaction_id"] = transaction_id
        raw["next"] = request.form.get("next", "")
        return render_transactions(edit_values=raw, edit_errors=errors, status=400)

    if not database.update_transaction(session["user_id"], transaction_id, **clean):
        abort(404)
    flash(f"“{clean['transaction_name']}” updated.", "success")
    return return_to_transactions()


@app.route("/transactions/<int:transaction_id>/delete", methods=["POST"])
@login_required
def delete_transaction(transaction_id):
    if not database.delete_transaction(session["user_id"], transaction_id):
        abort(404)
    flash("Transaction deleted.", "success")
    return return_to_transactions()


@app.route("/export")
@login_required
def export_page():
    current = today()
    return render_template(
        "export.html",
        start=request.args.get("start", current.replace(day=1).isoformat()),
        end=request.args.get("end", current.isoformat()),
        overview=database.get_account_overview(session["user_id"]),
    )


@app.route("/export/download")
@login_required
def export_download():
    try:
        start = date.fromisoformat(request.args.get("start", ""))
        end = date.fromisoformat(request.args.get("end", ""))
    except ValueError:
        flash("Choose a valid start date and end date.", "error")
        return redirect(url_for("export_page"))

    if start > end:
        flash("The start date must be on or before the end date.", "error")
        return redirect(url_for("export_page", start=start, end=end))

    rows = database.get_transactions_between(session["user_id"], start, end)
    if not rows:
        flash(f"No transactions found between {start:%d %b %Y} and {end:%d %b %Y}.", "error")
        return redirect(url_for("export_page", start=start, end=end))

    filename = f"prism_transactions_{start}_to_{end}.csv"
    return Response(
        analysis.make_export_csv(rows),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.route("/import", methods=["POST"])
@login_required
def import_csv():
    uploaded = request.files.get("csv_file")
    if uploaded is None or not uploaded.filename:
        flash("Choose a CSV file to import.", "error")
        return redirect(url_for("export_page"))
    if not uploaded.filename.lower().endswith(".csv"):
        flash("Only .csv files can be imported.", "error")
        return redirect(url_for("export_page"))

    try:
        records, skipped = analysis.read_import_csv(uploaded.stream)
    except ValueError as problem:
        flash(str(problem), "error")
        return redirect(url_for("export_page"))

    if not records:
        flash("No valid records were found in the file. Check the column format.", "error")
        return redirect(url_for("export_page"))

    database.add_many_transactions(session["user_id"], records)
    imported = len(records)
    message = f"Imported {imported} transaction{'s' if imported != 1 else ''}."
    if skipped:
        message += f" {skipped} invalid or duplicate row{'s were' if skipped != 1 else ' was'} skipped."
    flash(message, "success")
    return redirect(url_for("transactions"))


@app.route("/about")
def about():
    return render_template("about.html")


if __name__ == "__main__":
    if not os.environ.get("DATABASE_URL", "").strip():
        logger.warning("DATABASE_URL is not set. Add your Neon connection string to the "
                       ".env file in the project folder, then restart the app.")
    app.run(debug=os.environ.get("FLASK_DEBUG", "false").lower() == "true")
