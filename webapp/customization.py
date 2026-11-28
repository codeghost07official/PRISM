"""
J.L. FinCore web layer - the Customization section (beyond the CBSE syllabus).

Display name, logo, banner and theme for each user. Everything is stored in the
user_preferences table, one row per user, and always looked up through the
signed-in user's id, so nobody can read or change another user's settings.

Uploaded images are decoded, cropped and re-encoded with Pillow. Only the new
image is kept, in the database, so nothing an attacker uploaded is ever stored
or served as it was sent, and no file paths are involved.
"""

import io
import time

from flask import (Blueprint, Response, abort, flash, jsonify, redirect, render_template,
                   request, session, url_for)
from PIL import Image, ImageColor, ImageOps, UnidentifiedImageError

from webapp import themes
from webapp.auth import login_required
from core.database import get_cursor

customization = Blueprint("customization", __name__, url_prefix="/customization")

CREATE_PREFERENCES_TABLE = """
CREATE TABLE IF NOT EXISTS user_preferences (
    user_id          INT PRIMARY KEY,
    display_name     VARCHAR(40),
    theme            VARCHAR(30) NOT NULL DEFAULT 'dark',
    accent_color     VARCHAR(7),
    seasonal_effects BOOLEAN     NOT NULL DEFAULT TRUE,
    logo             BLOB,
    logo_shape       VARCHAR(5),
    logo_version     BIGINT,
    banner           BLOB,
    banner_shape     VARCHAR(5),
    banner_version   BIGINT,
    sound_enabled    BOOLEAN     NOT NULL DEFAULT TRUE,
    sound_volume     SMALLINT    NOT NULL DEFAULT 60,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
)
"""

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
ALLOWED_IMAGE_FORMATS = ("JPEG", "PNG", "WEBP", "GIF")
MAX_DISPLAY_NAME = 40

# Each shape is a width-to-height ratio. Only these can be saved.
IMAGE_KINDS = {
    "logo": {"label": "Logo", "shapes": {"1:1": 1.0, "2:1": 2.0}, "max_width": 800, "format": "PNG", "mimetype": "image/png"},
    "banner": {"label": "Banner", "shapes": {"3:1": 3.0, "4:1": 4.0, "5:1": 5.0, "6:1": 6.0}, "max_width": 1920, "format": "JPEG", "mimetype": "image/jpeg"},
}
COMMON_COLOURS = ["#3ecf8e", "#0f766e", "#2563eb", "#7c3aed", "#db2777", "#dc2626", "#ea580c", "#ca8a04"]
RETURN_TABS = {"customization.save_accent": "accent", "customization.save_name": "personalization",
               "customization.save_image": "personalization", "customization.remove_image": "personalization"}
DEFAULT_PREFERENCES = {"name": "", "theme": themes.DEFAULT_THEME, "accent": None, "seasonal": True,
                       "logo_v": None, "logo_shape": None, "banner_v": None, "banner_shape": None,
                       "sound": True, "sound_volume": 60}


# ---------------------------------------------------------------------------
# Reading and saving preferences
# ---------------------------------------------------------------------------

def create_preferences_table():
    with get_cursor() as cursor:
        cursor.execute(CREATE_PREFERENCES_TABLE)


def load_preferences(user_id):
    """Copy this user's settings into the session, so that drawing a page needs
    no extra trip to the database. Called at login."""
    with get_cursor() as cursor:
        cursor.execute(
            """
            SELECT display_name, theme, accent_color, seasonal_effects,
                   logo_version, logo_shape, banner_version, banner_shape, sound_enabled, sound_volume
            FROM user_preferences WHERE user_id = ?
            """,
            (user_id,),
        )
        row = cursor.fetchone()
    preferences = dict(DEFAULT_PREFERENCES)
    if row:
        preferences.update(
            name=row["display_name"] or "",
            theme=row["theme"] if themes.is_valid_theme(row["theme"]) else themes.DEFAULT_THEME,
            accent=row["accent_color"], seasonal=bool(row["seasonal_effects"]),
            logo_v=row["logo_version"], logo_shape=row["logo_shape"],
            banner_v=row["banner_version"], banner_shape=row["banner_shape"],
            sound=bool(row["sound_enabled"]), sound_volume=row["sound_volume"],
        )
    session["prefs"] = preferences


def _save(user_id, column, value):
    """Save one setting. column always comes from this file, never from the user."""
    with get_cursor() as cursor:
        cursor.execute(
            f"""
            INSERT INTO user_preferences (user_id, {column}) VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET {column} = excluded.{column}
            """,
            (user_id, value),
        )


def _update_session(**changes):
    preferences = dict(session["prefs"])
    preferences.update(changes)
    session["prefs"] = preferences


def _save_image(user_id, kind, data, shape, version):
    with get_cursor() as cursor:
        cursor.execute(
            f"""
            INSERT INTO user_preferences (user_id, {kind}, {kind}_shape, {kind}_version)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                {kind} = excluded.{kind}, {kind}_shape = excluded.{kind}_shape,
                {kind}_version = excluded.{kind}_version
            """,
            (user_id, data, shape, version),
        )


def _remove_image(user_id, kind):
    with get_cursor() as cursor:
        cursor.execute(
            f"UPDATE user_preferences SET {kind} = NULL, {kind}_shape = NULL, {kind}_version = NULL WHERE user_id = ?",
            (user_id,),
        )


def _read_image(user_id, kind):
    with get_cursor() as cursor:
        cursor.execute(f"SELECT {kind} AS image FROM user_preferences WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
    return bytes(row["image"]) if row and row["image"] is not None else None


# ---------------------------------------------------------------------------
# What every page needs (used by base.html)
# ---------------------------------------------------------------------------

def page_settings():
    preferences = session.get("prefs") or DEFAULT_PREFERENCES
    signed_in = "user_id" in session
    theme = preferences["theme"]
    name = (preferences["name"] or session.get("username", "")) if signed_in else ""
    settings = {
        "theme": theme,
        "theme_css": themes.css_for(theme, preferences["accent"]),
        "effects_on": preferences["seasonal"],
        "sound_on": preferences.get("sound", True),
        "sound_volume": preferences.get("sound_volume", 60),
        "display_name": name,
        "marquee": f"Welcome back, {name}! — Your finances, clearly managed with J.L. FinCore.",
        "logo_url": None, "banner_url": None,
        "logo_shape": preferences["logo_shape"], "banner_shape": preferences["banner_shape"],
    }
    if preferences["logo_v"]:
        settings["logo_url"] = url_for("customization.image", kind="logo", v=preferences["logo_v"])
    if preferences["banner_v"]:
        settings["banner_url"] = url_for("customization.image", kind="banner", v=preferences["banner_v"])
    return settings


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def clean_colour(text):
    """Turn '#0f766e', 'teal' or 'rgb(1,2,3)' into '#rrggbb', or return None."""
    try:
        colour = ImageColor.getrgb(text.strip())
    except (ValueError, AttributeError):
        return None
    return "#%02x%02x%02x" % tuple(colour[:3])


def _finished(message, category="success", **data):
    """Answer a fetch() request with JSON, or an ordinary form with a redirect."""
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify(ok=category == "success", message=message, **data), 200 if category == "success" else 400
    flash(message, category)
    return redirect(url_for("customization.page", _anchor=RETURN_TABS.get(request.endpoint, "appearance")))


def _theme_response(message):
    preferences = session["prefs"]
    theme = preferences["theme"]
    return _finished(message, theme=theme, tokens=themes.tokens_for(theme, preferences["accent"]),
                     effects=preferences["seasonal"],
                     accent=preferences["accent"], accent_allowed=themes.accent_is_customisable(theme))


def crop_image(data, kind, shape, x, y, width):
    """Decode an upload, cut out the chosen area and encode it again.
    Raises ValueError with a message the user can understand."""
    rules = IMAGE_KINDS[kind]
    ratio = rules["shapes"][shape]
    try:
        image = Image.open(io.BytesIO(data), formats=ALLOWED_IMAGE_FORMATS)
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise ValueError("That image has too many pixels. Please use one under 40 megapixels.")
        image = ImageOps.exif_transpose(image)  # match how browsers show rotated photos
        image.load()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("That file is not a supported image. Please use JPG, PNG, WEBP or GIF.")

    width = min(max(width, 1), image.width)
    height = round(width / ratio)
    if height > image.height:
        height = image.height
        width = round(height * ratio)
    if width < 32 or height < 16:
        raise ValueError("The selected area is too small. Zoom out or choose a larger image.")
    x = min(max(x, 0), image.width - width)
    y = min(max(y, 0), image.height - height)
    result = image.crop((x, y, x + width, y + height))

    if result.width > rules["max_width"]:
        result = result.resize((rules["max_width"], round(rules["max_width"] / ratio)), Image.LANCZOS)

    buffer = io.BytesIO()
    if rules["format"] == "PNG":
        result.convert("RGBA").save(buffer, "PNG", optimize=True)
    else:
        flattened = Image.new("RGB", result.size, "white")
        rgba = result.convert("RGBA")
        flattened.paste(rgba, mask=rgba.getchannel("A"))
        flattened.save(buffer, "JPEG", quality=86, optimize=True, progressive=True)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@customization.route("/")
@login_required
def page():
    preferences = session["prefs"]
    preview_css = [themes.css_for(key, preferences["accent"], f".theme-preview-{key}") for key in themes.THEMES]
    normal = {key: value for key, value in themes.THEMES.items() if value["category"] == "normal"}
    special = {key: value for key, value in themes.THEMES.items() if value["category"] == "special"}
    current_theme = preferences["theme"]
    accent = preferences["accent"] or themes.THEMES[current_theme]["accent"]
    return render_template(
        "customization.html", prefs=preferences, normal_themes=normal, special_themes=special,
        preview_css=preview_css, current_accent=accent, common_colours=COMMON_COLOURS,
        accent_allowed=themes.accent_is_customisable(current_theme),
        image_kinds=IMAGE_KINDS, max_image_mb=MAX_IMAGE_BYTES // (1024 * 1024),
        max_name=MAX_DISPLAY_NAME, active_theme_label=themes.THEMES[current_theme]["label"],
    )


@customization.route("/name", methods=["POST"])
@login_required
def save_name():
    name = " ".join(request.form.get("display_name", "").split())
    if len(name) > MAX_DISPLAY_NAME:
        return _finished(f"Keep your display name to {MAX_DISPLAY_NAME} characters.", "error")
    if not name.isprintable():
        return _finished("Your display name contains characters that cannot be shown.", "error")
    _save(session["user_id"], "display_name", name or None)
    _update_session(name=name)
    return _finished("Display name saved." if name else "Display name cleared. Your username will be shown.")


@customization.route("/theme", methods=["POST"])
@login_required
def save_theme():
    theme = request.form.get("theme", "")
    if not themes.is_valid_theme(theme):
        return _finished("Please choose one of the listed themes.", "error")
    _save(session["user_id"], "theme", theme)
    _update_session(theme=theme)
    return _theme_response(f"{themes.THEMES[theme]['label']} theme applied.")


@customization.route("/accent", methods=["POST"])
@login_required
def save_accent():
    if request.form.get("reset"):
        accent = None
    else:
        accent = clean_colour(request.form.get("accent", ""))
        if accent is None:
            return _finished("That is not a colour we recognise. Try a code like #0f766e or a name like teal.", "error")
    _save(session["user_id"], "accent_color", accent)
    _update_session(accent=accent)
    return _theme_response("Accent colour reset." if accent is None else "Accent colour applied.")


@customization.route("/accent-preview")
@login_required
def accent_preview():
    """Work out how a colour would look, without saving anything."""
    theme = request.args.get("theme", "")
    accent = clean_colour(request.args.get("color", ""))
    if not themes.is_valid_theme(theme) or not themes.accent_is_customisable(theme) or accent is None:
        return jsonify(ok=False, message="That is not a colour we recognise. Try a code like #0f766e or a name like teal.")
    return jsonify(ok=True, hex=accent, tokens=themes.tokens_for(theme, accent),
                   adjusted=themes.accent_was_adjusted(theme, accent))


@customization.route("/seasonal", methods=["POST"])
@login_required
def save_seasonal():
    enabled = request.form.get("seasonal") == "on"
    _save(session["user_id"], "seasonal_effects", enabled)
    _update_session(seasonal=enabled)
    return _theme_response("Theme animations turned on." if enabled else "Theme animations turned off.")


@customization.route("/sound", methods=["POST"])
@login_required
def save_sound():
    enabled = request.form.get("enabled") == "on"
    volume = request.form.get("volume", type=int)
    if volume is None or not 0 <= volume <= 100:
        return jsonify(ok=False, message="Please choose a volume between 0 and 100."), 400
    with get_cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO user_preferences (user_id, sound_enabled, sound_volume) VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET sound_enabled = excluded.sound_enabled, sound_volume = excluded.sound_volume
            """,
            (session["user_id"], enabled, volume),
        )
    _update_session(sound=enabled, sound_volume=volume)
    return jsonify(ok=True)


@customization.route("/image/<any(logo,banner):kind>", methods=["POST"])
@login_required
def save_image(kind):
    uploaded = request.files.get("image")
    if uploaded is None or not uploaded.filename:
        return _finished("Please choose an image.", "error")
    data = uploaded.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        return _finished(f"Please choose an image under {MAX_IMAGE_BYTES // (1024 * 1024)} MB.", "error")
    shape = request.form.get("shape", "")
    if shape not in IMAGE_KINDS[kind]["shapes"]:
        return _finished("Please choose one of the listed shapes.", "error")
    try:
        x = int(float(request.form.get("x", "")))
        y = int(float(request.form.get("y", "")))
        width = int(float(request.form.get("width", "")))
        result = crop_image(data, kind, shape, x, y, width)
    except ValueError as problem:
        message = str(problem) if str(problem).startswith(("That", "The selected")) else "The crop selection was not valid. Please try again."
        return _finished(message, "error")

    version = int(time.time() * 1000)
    _save_image(session["user_id"], kind, result, shape, version)
    _update_session(**{f"{kind}_v": version, f"{kind}_shape": shape})
    message = f"{IMAGE_KINDS[kind]['label']} saved."
    if request.headers.get("X-Requested-With") == "fetch":
        flash(message, "success")  # the page reloads to show the new image
    return _finished(message)


@customization.route("/image/<any(logo,banner):kind>/remove", methods=["POST"])
@login_required
def remove_image(kind):
    _remove_image(session["user_id"], kind)
    _update_session(**{f"{kind}_v": None, f"{kind}_shape": None})
    return _finished(f"{IMAGE_KINDS[kind]['label']} removed.")


@customization.route("/image/<any(logo,banner):kind>")
@login_required
def image(kind):
    """Serve the signed-in user's own image. There is no user id in the address,
    so one user cannot ask for another user's image."""
    data = _read_image(session["user_id"], kind)
    if data is None:
        abort(404)
    response = Response(data, mimetype=IMAGE_KINDS[kind]["mimetype"])
    # The address changes whenever the image changes, so the browser can keep it.
    response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    return response
