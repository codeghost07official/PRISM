"""
J.L. FinCore web layer - chatbot pages and requests (beyond the CBSE syllabus).

Every route needs a signed-in user and works only on that user's own data.
Gemini is only ever called from the server, so the API key never reaches the browser.
"""

import io
import threading
import time
from collections import defaultdict, deque

from flask import (Blueprint, Response, abort, flash, jsonify, redirect, render_template,
                   request, session, url_for)
from PIL import Image, ImageOps, UnidentifiedImageError

from webapp import chatbot_ai as ai
from webapp import chatbot_ollama as ollama
from webapp import chatbot_providers as providers
from webapp import chatbot_store as store
from webapp.auth import login_required
from webapp.customization import ALLOWED_IMAGE_FORMATS, MAX_IMAGE_PIXELS

chatbot = Blueprint("chatbot", __name__, url_prefix="/chatbot")

MAX_MESSAGE = 4000
MAX_NAME = 30
MAX_INSTRUCTIONS = 1500
MAX_MEMORY_TEXT = 300
MAX_AUDIO_BYTES = 8 * 1024 * 1024
MIN_AUDIO_BYTES = 1024
MAX_AVATAR_BYTES = 4 * 1024 * 1024
AVATARS = {"orbit": "Orbit", "spark": "Spark", "owl": "Owl", "leaf": "Leaf", "bot": "Robot", "coin": "Coin"}
MAX_DB_ID = 2 ** 63 - 1       # the largest id the database can hold
RATE_LIMITS = {"message": 20, "speak": 60, "transcribe": 15, "preview": 10}   # requests per minute

_recent_requests = defaultdict(deque)
_rate_lock = threading.Lock()


def _within_limit(kind):
    now = time.monotonic()
    with _rate_lock:
        recent = _recent_requests[(session["user_id"], kind)]
        while recent and now - recent[0] > 60:
            recent.popleft()
        if len(recent) >= RATE_LIMITS[kind]:
            return False
        recent.append(now)
        return True


def _db_id(text):
    """A record id from a form. Anything else is treated as if it were not sent."""
    value = int(text)
    if not 0 < value <= MAX_DB_ID:
        raise ValueError("Not a record id.")
    return value


@chatbot.before_request
def reject_impossible_ids():
    if any(isinstance(value, int) and value > MAX_DB_ID for value in (request.view_args or {}).values()):
        abort(404)


def _problem(message, status=400, kind="invalid"):
    return jsonify(ok=False, error=message, kind=kind), status


def _gemini_problem(error):
    return _problem(error.message, 503 if error.kind == "not_configured" else 502, error.kind)


def _too_fast():
    return _problem("You're sending requests very quickly. Please wait a moment.", 429, "rate_limit")


def _clean_line(text, limit):
    """One line of readable text: no control characters or prompt-like markup."""
    text = " ".join(str(text).split())[:limit]
    return "".join(character for character in text if character.isprintable() and character not in "<>{}")


def _timestamp(value):
    return value.isoformat()


def _message_json(row):
    return {"id": row["message_id"], "role": row["role"], "content": row["content"], "created_at": _timestamp(row["created_at"])}


# ---------------------------------------------------------------------------
# What every page needs (the floating widget)
# ---------------------------------------------------------------------------

def _avatar_url(settings):
    if settings.get("avatar_version"):
        return url_for("chatbot.avatar", v=settings["avatar_version"])
    return url_for("static", filename=f"avatars/{settings['avatar_choice']}.svg")


def _remember_in_session(settings):
    session["bot"] = {"name": settings["bot_name"], "avatar_choice": settings["avatar_choice"],
                      "avatar_version": settings["avatar_version"], "speech": settings["speech_enabled"],
                      "rate": settings["speech_rate"], "provider": settings["ai_provider"],
                      "provider_label": providers.describe(settings)}


def load_widget_settings(user_id):
    _remember_in_session(store.get_settings(user_id))


@chatbot.app_context_processor
def widget_context():
    details = session.get("bot")
    if "user_id" not in session or not details:
        return {"chat": None}
    # Only a Gemini-only setting is blocked by a missing Gemini key; Ollama and Automatic still work.
    problem = ai.configuration_problem() if details.get("provider", "gemini") == "gemini" else None
    return {"chat": {"name": details["name"], "avatar": _avatar_url(details), "speech": details["speech"],
                     "rate": details["rate"], "problem": problem,
                     "provider_label": details.get("provider_label", "Gemini")}}


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------

@chatbot.route("/message", methods=["POST"])
@login_required
def message():
    user_id = session["user_id"]
    if not _within_limit("message"):
        return _too_fast()
    text = ai.redact_secrets(request.form.get("text", "").strip())
    if not text:
        return _problem("Please type a message first.")
    if len(text) > MAX_MESSAGE:
        return _problem(f"Please keep messages under {MAX_MESSAGE} characters.")

    conversation = None
    if request.form.get("conversation_id"):
        requested = request.form.get("conversation_id", type=_db_id)
        conversation = store.get_conversation(user_id, requested) if requested else None
        if conversation is None:
            return _problem("That conversation could not be found.", 404)

    settings = store.get_settings(user_id)
    try:
        reply, used = providers.reply(user_id, settings, conversation, text)
    except ai.GeminiError as error:
        return _gemini_problem(error)

    # Saved only after success, so a failed attempt leaves no half-finished exchange.
    conversation_id = conversation["conversation_id"] if conversation else store.create_conversation(user_id, _clean_line(text, 60) or "New conversation")
    saved = store.add_exchange(user_id, conversation_id, text, reply)
    ai.schedule_after_reply(user_id, conversation_id, text, settings["memory_enabled"],
                            used["model"] if used["provider"] == "ollama" else None)
    note = f"Answered by {used['label']} because Gemini couldn't be reached." if used["fallback"] else ""
    speak = settings["speech_enabled"] and (used["provider"] == "gemini" or providers.speech_available())
    return jsonify(ok=True, conversation_id=conversation_id, title=conversation["title"] if conversation else _clean_line(text, 60),
                   messages=[_message_json(row) for row in saved], speak=speak, answered_by=used["label"], note=note)


@chatbot.route("/conversations")
@login_required
def conversations():
    return jsonify(ok=True, conversations=[
        {"id": row["conversation_id"], "title": row["title"], "updated_at": _timestamp(row["updated_at"]), "preview": row["preview"] or ""}
        for row in store.list_conversations(session["user_id"])])


@chatbot.route("/conversations/<int:conversation_id>")
@login_required
def conversation_messages(conversation_id):
    user_id = session["user_id"]
    found = store.get_conversation(user_id, conversation_id)
    if found is None:
        return _problem("That conversation could not be found.", 404)
    before = request.args.get("before", type=_db_id)
    rows = store.list_messages(user_id, conversation_id, before_id=before)
    return jsonify(ok=True, id=conversation_id, title=found["title"], messages=[_message_json(row) for row in rows],
                   has_more=len(rows) == 30)


@chatbot.route("/conversations/<int:conversation_id>/rename", methods=["POST"])
@login_required
def rename_conversation(conversation_id):
    title = _clean_line(request.form.get("title", ""), 80)
    if not title:
        return _problem("Please enter a name.")
    if not store.rename_conversation(session["user_id"], conversation_id, title):
        return _problem("That conversation could not be found.", 404)
    return jsonify(ok=True, title=title)


@chatbot.route("/conversations/<int:conversation_id>/delete", methods=["POST"])
@login_required
def delete_conversation(conversation_id):
    if not store.delete_conversation(session["user_id"], conversation_id):
        return _problem("That conversation could not be found.", 404)
    return jsonify(ok=True)


@chatbot.route("/conversations/clear", methods=["POST"])
@login_required
def clear_conversations():
    if request.form.get("confirm") != "yes":
        return _problem("Please confirm before clearing your history.")
    return jsonify(ok=True, deleted=store.clear_conversations(session["user_id"]))


# ---------------------------------------------------------------------------
# Voice
# ---------------------------------------------------------------------------

def _audio_type(data):
    """Work out the real format from the file's first bytes, ignoring its claimed type."""
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "audio/webm"
    if data[:4] == b"OggS":
        return "audio/ogg"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if data[4:8] == b"ftyp":
        return "audio/m4a"
    return None


@chatbot.route("/transcribe", methods=["POST"])
@login_required
def transcribe():
    if not _within_limit("transcribe"):
        return _too_fast()
    uploaded = request.files.get("audio")
    if uploaded is None:
        return _problem("No recording was received.")
    data = uploaded.read(MAX_AUDIO_BYTES + 1)     # held in memory only, never written to disk
    if len(data) > MAX_AUDIO_BYTES:
        return _problem("That recording is too long. Please keep it under a minute.")
    if len(data) < MIN_AUDIO_BYTES:
        return _problem("I didn't catch anything. Please try recording again.", kind="empty")
    mime_type = _audio_type(data)
    if mime_type is None:
        return _problem("That audio format isn't supported by this browser's recording.", 415, "unsupported")
    try:
        text = ai.transcribe(data, mime_type)
    except ai.GeminiError as error:
        return _gemini_problem(error)
    if not text:
        return _problem("I couldn't make out any words. Please try again.", kind="empty")
    return jsonify(ok=True, text=text[:MAX_MESSAGE])


@chatbot.route("/speak", methods=["POST"])
@login_required
def speak():
    """Speak part of one of the user's saved replies. Only stored replies can be
    spoken, so this cannot be used to turn arbitrary text into speech."""
    if not _within_limit("speak"):
        return _too_fast()
    message_id = request.form.get("message_id", type=_db_id)
    chunk = request.form.get("chunk", 0, type=int)
    content = store.get_assistant_message(session["user_id"], message_id) if message_id else None
    if content is None:
        return _problem("That message could not be found.", 404)
    chunks = ai.speech_chunks(content)
    if not 0 <= chunk < len(chunks):
        return _problem("There is nothing more to read.", 404)
    voice = store.get_settings(session["user_id"])["voice"]
    try:
        audio = ai.synthesize(chunks[chunk], voice)
    except ai.GeminiError as error:
        return _gemini_problem(error)
    response = Response(audio, mimetype="audio/wav")
    response.headers["X-Speech-Chunks"] = str(len(chunks))
    return response


@chatbot.route("/settings/voice-preview", methods=["POST"])
@login_required
def voice_preview():
    if not _within_limit("preview"):
        return _too_fast()
    voice = request.form.get("voice", "")
    if voice not in ai.VOICES:
        return _problem("Please choose one of the listed voices.")
    name = store.get_settings(session["user_id"])["bot_name"]
    try:
        audio = ai.synthesize(f"Hello, I'm {name}. This is how I will sound when I read out your replies.", voice)
    except ai.GeminiError as error:
        return _gemini_problem(error)
    return Response(audio, mimetype="audio/wav")


# ---------------------------------------------------------------------------
# Chatbot Settings
# ---------------------------------------------------------------------------

@chatbot.route("/settings")
@login_required
def settings_page():
    user_id = session["user_id"]
    settings = store.get_settings(user_id)
    return render_template(
        "chatbot_settings.html", settings=settings, presets=ai.PRESETS, voices=ai.VOICES, avatars=AVATARS,
        providers=providers.PROVIDERS, local_models=ollama.MODELS, provider_label=providers.describe(settings),
        avatar_url=_avatar_url(settings), problem=ai.configuration_problem(), max_name=MAX_NAME,
        max_instructions=MAX_INSTRUCTIONS, **_memory_context(user_id),
    )


def _memory_context(user_id):
    grouped = {key: [] for key in ai.MEMORY_CATEGORIES}
    for memory in store.list_memories(user_id):
        grouped[memory["category"]].append(memory)
    return {"memories": grouped, "memory_labels": ai.MEMORY_CATEGORIES, "source_labels": ai.MEMORY_SOURCES,
            "has_memories": any(grouped.values()), "max_memory": MAX_MEMORY_TEXT}


@chatbot.route("/settings/memories")
@login_required
def settings_memories():
    """The saved memories list alone. Memories are extracted just after a reply."""
    return render_template("_chatbot_memories.html", **_memory_context(session["user_id"]))


def _saved(message, settings=None):
    if settings is None:
        settings = store.get_settings(session["user_id"])
    _remember_in_session(settings)
    return jsonify(ok=True, message=message, name=settings["bot_name"], avatar=_avatar_url(settings),
                   speech=settings["speech_enabled"], rate=settings["speech_rate"],
                   provider=settings["ai_provider"], provider_label=providers.describe(settings))


@chatbot.route("/settings/identity", methods=["POST"])
@login_required
def save_identity():
    name = _clean_line(request.form.get("bot_name", ""), MAX_NAME)
    if not name:
        return _problem("Please give your assistant a name.")
    choice = request.form.get("avatar_choice", "")
    if choice not in AVATARS:
        return _problem("Please choose one of the listed avatars.")
    store.save_settings(session["user_id"], bot_name=name, avatar_choice=choice,
                        user_address=_clean_line(request.form.get("user_address", ""), MAX_NAME))
    return _saved("Identity saved.")


@chatbot.route("/settings/avatar", methods=["POST"])
@login_required
def upload_avatar():
    uploaded = request.files.get("avatar")
    if uploaded is None or not uploaded.filename:
        return _problem("Please choose an image.")
    data = uploaded.read(MAX_AVATAR_BYTES + 1)
    if len(data) > MAX_AVATAR_BYTES:
        return _problem("Please choose an image under 4 MB.")
    try:
        image = Image.open(io.BytesIO(data), formats=ALLOWED_IMAGE_FORMATS)
        if image.width * image.height > MAX_IMAGE_PIXELS:
            return _problem("That image is too large. Please use one under 40 megapixels.")
        image = ImageOps.exif_transpose(image).convert("RGBA")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return _problem("That file is not a supported image. Please use JPG, PNG, WEBP or GIF.")
    # Re-drawing the picture means nothing from the uploaded file itself is kept.
    buffer = io.BytesIO()
    ImageOps.fit(image, (256, 256), Image.LANCZOS).save(buffer, "PNG", optimize=True)
    store.save_avatar(session["user_id"], buffer.getvalue(), int(time.time() * 1000))
    return _saved("Avatar uploaded.")


@chatbot.route("/settings/avatar/remove", methods=["POST"])
@login_required
def remove_avatar():
    store.remove_avatar(session["user_id"])
    return _saved("Uploaded avatar removed.")


@chatbot.route("/avatar")
@login_required
def avatar():
    """The signed-in user's own uploaded avatar. No user id appears in the address."""
    data = store.read_avatar(session["user_id"])
    if data is None:
        abort(404)
    response = Response(data, mimetype="image/png")
    response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    return response


@chatbot.route("/settings/personality", methods=["POST"])
@login_required
def save_personality():
    preset = request.form.get("preset", "")
    if preset not in ai.PRESETS:
        return _problem("Please choose one of the listed personalities.")
    instructions = request.form.get("custom_instructions", "").strip()
    if len(instructions) > MAX_INSTRUCTIONS:
        return _problem(f"Please keep instructions under {MAX_INSTRUCTIONS} characters.")
    store.save_settings(session["user_id"], preset=preset, custom_instructions=ai.redact_secrets(instructions)[:MAX_INSTRUCTIONS] or None)
    return _saved("Personality saved.")


@chatbot.route("/settings/preview-style", methods=["POST"])
@login_required
def preview_style():
    if not _within_limit("preview"):
        return _too_fast()
    preset = request.form.get("preset", "")
    if preset not in ai.PRESETS:
        return _problem("Please choose one of the listed personalities.")
    settings = store.get_settings(session["user_id"])
    settings.update(preset=preset, custom_instructions=request.form.get("custom_instructions", "").strip()[:MAX_INSTRUCTIONS])
    try:
        return jsonify(ok=True, text=ai.preview_style(settings))
    except ai.GeminiError as error:
        return _gemini_problem(error)


@chatbot.route("/settings/voice", methods=["POST"])
@login_required
def save_voice():
    voice = request.form.get("voice", "")
    if voice not in ai.VOICES:
        return _problem("Please choose one of the listed voices.")
    try:
        rate = float(request.form.get("speech_rate", "1"))
    except ValueError:
        return _problem("Please choose a valid speed.")
    if not 0.75 <= rate <= 1.5:
        return _problem("Please choose a speed between 0.75 and 1.5.")
    store.save_settings(session["user_id"], voice=voice, speech_rate=rate,
                        speech_enabled=request.form.get("speech_enabled") == "on")
    return _saved("Voice settings saved.")


@chatbot.route("/settings/provider", methods=["POST"])
@login_required
def save_provider():
    provider = request.form.get("ai_provider", "")
    if provider not in providers.PROVIDERS:
        return _problem("Please choose Gemini, Ollama or Automatic.")
    changes = {"ai_provider": provider}
    model = request.form.get("ollama_model")
    if model:
        if model not in ollama.MODELS:
            return _problem("Please choose one of the two local models.")
        changes["ollama_model"] = model
    store.save_settings(session["user_id"], **changes)
    return _saved(f"Now using {providers.describe(store.get_settings(session['user_id']))}.")


@chatbot.route("/settings/provider-status")
@login_required
def provider_status():
    """Whether Gemini can be reached and Ollama is running. No keys or addresses are included."""
    local = ollama.status(fresh=True)
    return jsonify(ok=True, gemini=providers.gemini_state(), ollama_running=local["running"],
                   models={name: {"label": info["label"], "installed": info["installed"]} for name, info in local["models"].items()})


def _back_to_memory(message, category="success"):
    flash(message, category)
    return redirect(url_for("chatbot.settings_page", _anchor="memory"))


def _forget_profile(user_id):
    """The overall summary may mention what just changed, so it must be rebuilt."""
    store.save_settings(user_id, context_summary=None, memory_changes=0)


@chatbot.route("/settings/memory", methods=["POST"])
@login_required
def set_memory():
    enabled = request.form.get("memory_enabled") == "on"
    store.save_settings(session["user_id"], memory_enabled=enabled)
    return _back_to_memory("Long-term memory turned on." if enabled else "Long-term memory turned off. Saved memories will not be used.")


@chatbot.route("/settings/memory/<int:memory_id>", methods=["POST"])
@login_required
def edit_memory(memory_id):
    content = _clean_line(request.form.get("content", ""), MAX_MEMORY_TEXT)
    if not content:
        return _back_to_memory("A memory cannot be empty. Delete it instead.", "error")
    if ai.SENSITIVE_MEMORY.search(content):
        return _back_to_memory("That looks like sensitive information, so it was not saved.", "error")
    if not store.update_memory(session["user_id"], memory_id, content, "stated"):
        abort(404)
    _forget_profile(session["user_id"])
    return _back_to_memory("Memory updated.")


@chatbot.route("/settings/memory/<int:memory_id>/delete", methods=["POST"])
@login_required
def delete_memory(memory_id):
    if not store.delete_memory(session["user_id"], memory_id):
        abort(404)
    _forget_profile(session["user_id"])
    return _back_to_memory("Memory deleted.")


@chatbot.route("/settings/memory/clear", methods=["POST"])
@login_required
def clear_memories():
    if request.form.get("confirm") != "yes":
        return _back_to_memory("Please confirm before clearing memories.", "error")
    deleted = store.clear_memories(session["user_id"])
    _forget_profile(session["user_id"])
    return _back_to_memory(f"{deleted} memor{'y' if deleted == 1 else 'ies'} cleared.")
