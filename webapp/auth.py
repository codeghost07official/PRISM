"""
J.L. FinCore web layer - authentication (beyond the CBSE syllabus).

Registration, login with a maths CAPTCHA, logout, the @login_required guard
and CSRF protection for every form.
"""

import hmac
import hashlib
import random
import re
import secrets
import time
from functools import wraps

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from core import database

auth = Blueprint("auth", __name__)

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,30}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CAPTCHA_LIFETIME_SECONDS = 300

# Used when a login name does not exist, so the response takes the same time
# as a real password check and does not reveal which usernames exist.
_DUMMY_HASH = generate_password_hash("fincore-dummy-password")


# ---------------------------------------------------------------------------
# CSRF protection
# ---------------------------------------------------------------------------

def get_csrf_token():
    """One random token per session; every form sends it back as a hidden field."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def verify_csrf():
    """Reject any POST request that does not carry the session's token."""
    if request.method != "POST":
        return
    expected = session.get("csrf_token", "")
    if not expected or not hmac.compare_digest(request.form.get("csrf_token", ""), expected):
        abort(400, description="Your session expired. Please reload the page and try again.")


# ---------------------------------------------------------------------------
# Maths CAPTCHA
# ---------------------------------------------------------------------------

def _captcha_digest(answer, issued_at):
    """The answer itself is never stored in the (readable) session cookie -
    only a keyed hash of it."""
    message = f"{answer}:{issued_at}".encode()
    return hmac.new(current_app.secret_key.encode(), message, hashlib.sha256).hexdigest()


def new_captcha():
    """Create a random question such as '18 + 7' and remember its answer."""
    operation = random.choice(["+", "-", "×"])
    if operation == "+":
        a, b = random.randint(2, 49), random.randint(2, 49)
        answer = a + b
    elif operation == "-":
        a, b = random.randint(10, 60), random.randint(1, 9)
        answer = a - b
    else:
        a, b = random.randint(2, 12), random.randint(2, 9)
        answer = a * b

    issued_at = int(time.time())
    session["captcha"] = {"digest": _captcha_digest(answer, issued_at), "issued_at": issued_at}
    return f"{a} {operation} {b}"


def captcha_is_correct(user_answer):
    """Check the answer. Each question can be used only once."""
    stored = session.pop("captcha", None)
    if not stored:
        return False
    if time.time() - stored["issued_at"] > CAPTCHA_LIFETIME_SECONDS:
        return False
    user_answer = user_answer.strip()
    if not re.fullmatch(r"\d{1,4}", user_answer):
        return False
    expected = _captcha_digest(int(user_answer), stored["issued_at"])
    return hmac.compare_digest(expected, stored["digest"])


@auth.route("/captcha")
def refresh_captcha():
    """Give the login page a fresh question without reloading."""
    return jsonify({"question": new_captcha()})


# ---------------------------------------------------------------------------
# Route guard
# ---------------------------------------------------------------------------

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


def load_preferences(user_id):
    from webapp.customization import load_preferences as load  # avoids a circular import
    load(user_id)


def _safe_next(target):
    """Only allow redirects to pages of this site (blocks 'open redirects')."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return url_for("dashboard")


# ---------------------------------------------------------------------------
# Register / Login / Logout
# ---------------------------------------------------------------------------

@auth.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    values = {"username": "", "email": ""}
    errors = {}
    if request.method == "POST":
        values["username"] = request.form.get("username", "").strip()
        values["email"] = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if not USERNAME_PATTERN.match(values["username"]):
            errors["username"] = "Use 3–30 letters, numbers or underscores."
        if len(values["email"]) > 120 or not EMAIL_PATTERN.match(values["email"]):
            errors["email"] = "Enter a valid email address."
        if len(password) < 8 or len(password) > 128:
            errors["password"] = "Use between 8 and 128 characters."
        elif not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
            errors["password"] = "Include at least one letter and one number."
        if password != confirm:
            errors["confirm_password"] = "Passwords do not match."

        if not errors:
            try:
                database.add_user(values["username"], values["email"],
                                  generate_password_hash(password))
            except database.DatabaseError as problem:
                # The database names the column that failed, e.g. "UNIQUE constraint failed: users.email".
                if "UNIQUE constraint failed" not in str(problem):
                    raise
                if "users.email" in str(problem):
                    errors["email"] = "An account with this email already exists."
                else:
                    errors["username"] = "This username is already taken."
            else:
                flash("Account created. Sign in to continue.", "success")
                return redirect(url_for("auth.login"))

    status = 400 if errors else 200
    return render_template("register.html", values=values, errors=errors), status


@auth.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    identifier = ""
    error = None
    next_page = request.values.get("next", "")
    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        answer = request.form.get("captcha_answer", "")

        if not identifier or not password:
            error = "Enter your username or email and your password."
        elif not captcha_is_correct(answer):
            error = "The answer to the security question was incorrect. Try the new question."
        else:
            user = database.find_user_for_login(identifier)
            password_hash = user["password_hash"] if user else _DUMMY_HASH
            if check_password_hash(password_hash, password) and user:
                session.clear()  # start a brand-new session (prevents session fixation)
                session.permanent = True
                session["user_id"] = user["user_id"]
                session["username"] = user["username"]
                load_preferences(user["user_id"])
                return redirect(_safe_next(next_page))
            error = "Incorrect username/email or password."

    question = new_captcha()
    status = 401 if error else 200
    return render_template("login.html", identifier=identifier, error=error,
                           question=question, next_page=next_page), status


@auth.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))
