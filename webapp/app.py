"""
J.L. FinCore web layer - the Flask application (beyond the CBSE syllabus).

This file only connects web pages to the academic code:
    core/database.py  -> all SQL
    core/analysis.py  -> all Pandas, NumPy and Matplotlib

Run with:   python -m webapp.app      (then open http://127.0.0.1:5000)
"""

import logging
import os
import secrets
import threading
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv
from flask import (Flask, Response, abort, flash, g, redirect, render_template,
                   request, session, url_for)

ROOT = Path(__file__).resolve().parent.parent

load_dotenv(ROOT / ".env")  # read the settings before anything uses them

from core import analysis, database
from webapp import chatbot as chat_routes, chatbot_store, customization as custom, file_formats, themes
from webapp.auth import auth, get_csrf_token, login_required, verify_csrf

logger = logging.getLogger("fincore")
logging.basicConfig(level=logging.INFO)

app = Flask(__name__,
            template_folder=str(ROOT / "frontend" / "templates"),
            static_folder=str(ROOT / "frontend" / "static"))

secret_key = os.environ.get("SECRET_KEY")
if not secret_key:
    logger.warning("SECRET_KEY is not set - using a temporary key (sessions reset on restart).")
    secret_key = secrets.token_hex(32)

app.config.update(
    SECRET_KEY=secret_key,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,  # no upload may be larger than this
)
app.register_blueprint(auth)
app.register_blueprint(custom.customization)
app.register_blueprint(chat_routes.chatbot)

# Indian Standard Time by default (UTC + 5:30).
TIMEZONE = timezone(timedelta(minutes=int(os.environ.get("TIMEZONE_OFFSET_MINUTES", "330"))))
PAGE_SIZE = 20
MAX_AMOUNT = Decimal("9999999999.99")
chart_lock = threading.Lock()  # Matplotlib can only draw one set of charts at a time


def today():
    return datetime.now(TIMEZONE).date()


# ---------------------------------------------------------------------------
# Request hooks, template helpers and error pages
# ---------------------------------------------------------------------------

app.config["SCHEMA_READY"] = False


@app.before_request
def before_each_request():
    g.csp_nonce = secrets.token_urlsafe(16)
    verify_csrf()
    if request.endpoint == "static":
        return None
    if request.endpoint == "about" and "user_id" not in session:
        return None
    if os.environ.get("MYSQL_PASSWORD") is None:
        return error_page(503, "Database not configured",
                          "J.L. FinCore is not connected to MySQL yet. Add your MySQL root password as "
                          "MYSQL_PASSWORD in the .env file, then restart the app.")
    if not app.config["SCHEMA_READY"]:
        database.create_tables()  # CREATE DATABASE / TABLE IF NOT EXISTS - runs once per server start
        custom.create_preferences_table()
        chatbot_store.create_tables()
        app.config["SCHEMA_READY"] = True
    if "user_id" in session and "prefs" not in session:
        custom.load_preferences(session["user_id"])  # sessions from before this feature
    if "user_id" in session and "bot" not in session:
        chat_routes.load_widget_settings(session["user_id"])


@app.after_request
def security_headers(response):
    response.headers["Content-Security-Policy"] = (
        f"default-src 'self'; img-src 'self' data:; style-src 'self' 'nonce-{g.csp_nonce}'; script-src 'self'; "
        "media-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if "user_id" in session:
        response.headers.setdefault("Cache-Control", "no-store")  # never cache private pages
    return response


app.jinja_env.filters["money"] = analysis.format_money
app.jinja_env.filters["nicedate"] = lambda d: d.strftime("%d %b %Y")
app.jinja_env.filters["hhmm"] = lambda t: t.strftime("%H:%M")
app.jinja_env.globals["csrf_token"] = get_csrf_token


@app.context_processor
def add_page_settings():
    return {"ui": custom.page_settings(), "csp_nonce": g.get("csp_nonce", "")}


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
    return error_page(413, "File too large", "Please upload a smaller file. Data files can be up to 5 MB and images up to 8 MB.")


@app.errorhandler(mysql.connector.Error)
def database_unavailable(error):
    # Details go to the server log only, never to the page.
    if error.errno in (2003, 2005):
        logger.error("Could not reach MySQL on localhost. Is the MySQL service running? (%s)", error.msg)
    elif error.errno == 1045:
        logger.error("MySQL refused the password. Check MYSQL_PASSWORD in the .env file.")
    else:
        logger.exception("Database error: %s", error)
    return error_page(503, "Service temporarily unavailable",
                      "J.L. FinCore could not reach its MySQL database. Check that MySQL is running, then try again.")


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


def all_time_totals(user_id):
    """Income, expense and balance over the user's whole history."""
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
    return totals


@app.route("/dashboard")
@login_required
def dashboard():
    """A quick overview. The charts and detailed figures are on the Analytics page."""
    if request.args.get("period"):      # links saved before Analytics had its own page
        return redirect(url_for("analytics_page", **request.args))
    user_id = session["user_id"]
    return render_template(
        "dashboard.html",
        totals=all_time_totals(user_id),
        recent=database.get_recent_transactions(user_id, 5),
        overview=database.get_account_overview(user_id),
    )


@app.route("/settings")
@login_required
def settings():
    """Settings opens at its first section. The two existing pages hold everything."""
    return redirect(url_for("customization.page"))


@app.route("/analytics")
@login_required
def analytics_page():
    """The page itself. The charts load separately (see below), so the
    all-time figures appear without waiting for them."""
    return render_template("analytics.html", totals=all_time_totals(session["user_id"]))


@app.route("/dashboard/analytics")
@login_required
def dashboard_analytics():
    """Only the analytics section, for one Day / Month / Year."""
    user_id = session["user_id"]
    period, reference = read_period_from_request()
    start, end, period_title = analysis.get_period_dates(period, reference)

    rows = database.get_transactions_between(user_id, start, end)
    monthly_rows = database.get_monthly_summary(user_id, reference.year) if period == "year" and rows else None
    preferences = session["prefs"]
    with chart_lock:
        analysis.use_chart_colours(themes.chart_colours(preferences["theme"], preferences["accent"]))
        analytics = analysis.build_analytics(rows, period, start, end, period_title, monthly_rows)
    return render_template(
        "_analytics.html",
        period=period, reference=reference, period_title=period_title, start=start, end=end,
        analytics=analytics,
        recurring=database.get_recurring_expenses(user_id, start, end) if rows else [],
        previous_link=url_for("analytics_page", **neighbour_period(period, reference, -1)),
        next_link=url_for("analytics_page", **neighbour_period(period, reference, 1)),
        is_current=(start <= today() <= end),
        today_link=url_for("analytics_page", period=period),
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


def render_export_page(import_errors=None, status=200):
    current = today()
    return render_template(
        "export.html",
        start=request.args.get("start", current.replace(day=1).isoformat()),
        end=request.args.get("end", current.isoformat()),
        chosen_format=request.args.get("format", "csv"),
        overview=database.get_account_overview(session["user_id"]),
        export_formats=file_formats.EXPORT_FORMATS,
        import_errors=import_errors,
        supported_imports=file_formats.SUPPORTED_IMPORTS,
        max_import_mb=file_formats.MAX_IMPORT_BYTES // (1024 * 1024),
    ), status


@app.route("/transactions/delete-selected", methods=["POST"])
@login_required
def delete_selected_transactions():
    selected = request.form.getlist("selected_ids")
    if not selected:
        flash("Select at least one transaction to delete.", "error")
        return return_to_transactions()
    if len(selected) > PAGE_SIZE or not all(value.isdecimal() and len(value) <= 18 for value in selected):
        flash("That selection was not valid, so nothing was deleted.", "error")
        return return_to_transactions()

    transaction_ids = sorted({int(value) for value in selected})
    deleted = database.delete_several_transactions(session["user_id"], transaction_ids)
    if deleted == len(transaction_ids):
        flash(f"{deleted} transaction{'s' if deleted != 1 else ''} deleted.", "success")
    else:
        flash(f"{deleted} of {len(transaction_ids)} selected transactions deleted. "
              "The others no longer exist.", "error")
    return return_to_transactions()


@app.route("/export")
@login_required
def export_page():
    return render_export_page()


def _with_export_marker(response):
    response.set_cookie("fincore_export_done", "1", max_age=60, samesite="Lax")
    return response


@app.route("/export/download")
@login_required
def export_download():
    export_format = request.args.get("format", "csv")
    if export_format not in file_formats.EXPORT_FORMATS:
        flash("Please choose one of the listed file formats.", "error")
        return redirect(url_for("export_page"))
    try:
        start = date.fromisoformat(request.args.get("start", ""))
        end = date.fromisoformat(request.args.get("end", ""))
    except ValueError:
        flash("Choose a valid start date and end date.", "error")
        return redirect(url_for("export_page"))

    back = redirect(url_for("export_page", start=start, end=end, format=export_format))
    if start > end:
        flash("The start date must be on or before the end date.", "error")
        return back

    rows = database.get_transactions_between(session["user_id"], start, end)
    if not rows:
        flash(f"No transactions found between {start:%d %b %Y} and {end:%d %b %Y}.", "error")
        return back

    subtitle = f"Transactions from {start:%d %b %Y} to {end:%d %b %Y} ({len(rows)} records)"
    try:
        content = file_formats.convert_export(analysis.make_export_csv(rows), export_format, subtitle)
    except ValueError as problem:
        flash(str(problem), "error")
        return back

    _, extension, mimetype = file_formats.EXPORT_FORMATS[export_format]
    filename = f"jl_fincore_transactions_{start}_to_{end}.{extension}"
    # Tells the page the file was produced, so its confirmation sound follows a real download.
    return _with_export_marker(Response(content, mimetype=mimetype,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'}))


@app.route("/import/template")
@login_required
def import_template():
    return Response(file_formats.IMPORT_TEMPLATE, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="jl_fincore_import_template.csv"'})


def records_not_yet_saved(user_id, records):
    """Leave out records that are already in the account, so that uploading the
    same file twice does not count the same money twice."""
    first_date = min(record[3] for record in records)
    last_date = max(record[3] for record in records)
    saved = set()
    for row in database.get_transactions_between(user_id, first_date, last_date):
        saved.add((row["transaction_name"], float(row["amount"]), row["transaction_type"],
                   row["transaction_date"], row["transaction_time"], row["description"] or ""))
    return [record for record in records if record not in saved]


@app.route("/import", methods=["POST"])
@login_required
def import_file():
    uploaded = request.files.get("data_file")
    if uploaded is None or not uploaded.filename:
        return render_export_page(["Please choose a file to import."], 400)

    data = uploaded.read(file_formats.MAX_IMPORT_BYTES + 1)
    if len(data) > file_formats.MAX_IMPORT_BYTES:
        return render_export_page([f"Please upload a file smaller than {file_formats.MAX_IMPORT_BYTES // (1024 * 1024)} MB."], 400)

    try:
        csv_text = file_formats.upload_to_csv(uploaded.filename, data)
        records, duplicates = analysis.read_import_csv(csv_text)
    except ValueError as problem:
        return render_export_page(str(problem).split("\n"), 400)

    new_records = records_not_yet_saved(session["user_id"], records)
    already_saved = len(records) - len(new_records)
    if not new_records:
        return render_export_page(["Every record in this file is already in your account, so nothing was imported."], 400)

    database.add_many_transactions(session["user_id"], new_records)
    imported = len(new_records)
    message = f"Imported {imported} transaction{'s' if imported != 1 else ''}."
    if duplicates:
        message += f" {duplicates} repeated row{'s were' if duplicates != 1 else ' was'} left out."
    if already_saved:
        message += f" {already_saved} record{'s were' if already_saved != 1 else ' was'} already in your account."
    flash(message, "success")
    return redirect(url_for("transactions"))


@app.route("/about")
def about():
    return render_template("about.html")


if __name__ == "__main__":
    if os.environ.get("MYSQL_PASSWORD") is None:
        logger.warning("MYSQL_PASSWORD is not set. Add your MySQL root password to the "
                       ".env file in the project folder, then restart the app.")
    print("\n  J.L. FinCore is running. Open http://127.0.0.1:5000 in your browser.\n")
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG", "false").lower() == "true")
