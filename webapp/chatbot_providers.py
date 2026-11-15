"""
J.L. FinCore web layer - choosing which AI answers (beyond the CBSE syllabus).

    gemini  Google Gemini, the default. Needs the internet.
    ollama  A local model on this computer. Works offline.
    auto    Gemini when it can be reached, otherwise Ollama.

Only Automatic ever changes provider by itself. A user who picked Gemini or Ollama
always gets that provider, or a clear message saying why it cannot answer.
"""

import logging
import socket
import threading
import time

from webapp import chatbot_ai as ai
from webapp import chatbot_ollama as ollama

logger = logging.getLogger("fincore.chatbot")

PROVIDERS = {
    "gemini": ("Gemini", "Google's AI. The default, and the most capable. Needs the internet."),
    "ollama": ("Ollama", "A model on this computer. Private and works offline, but slower and simpler."),
    "auto": ("Automatic", "Uses Gemini when it can be reached, and Ollama when you are offline."),
}
DEFAULT_PROVIDER = "gemini"
GEMINI_HOST = ("generativelanguage.googleapis.com", 443)
OFFLINE_MESSAGE = ("You're currently offline. Gemini requires an internet connection. "
                   "Please switch to Ollama to continue chatting locally.")
# Problems that mean Gemini cannot be reached or is not working right now. Automatic falls back on
# these, never on a refusal for safety or a wrong model name, which another model must not paper over.
FALLBACK_KINDS = {"network", "timeout", "busy", "quota", "failed", "not_configured", "offline", "empty"}

_online = {"at": 0.0, "value": None}
_online_lock = threading.Lock()


def gemini_online():
    """Can this computer reach Gemini's servers? A quick connection test, remembered briefly."""
    with _online_lock:
        keep = 60 if _online["value"] else 15
        if _online["value"] is not None and time.monotonic() - _online["at"] < keep:
            return _online["value"]
    try:
        with socket.create_connection(GEMINI_HOST, timeout=3):
            value = True
    except OSError:
        value = False
    with _online_lock:
        _online.update(at=time.monotonic(), value=value)
    return value


def gemini_state():
    if ai.configuration_problem():
        return "not_configured"
    return "online" if gemini_online() else "offline"


def describe(settings):
    """A short name for what the assistant is set to use, e.g. "Ollama · Llama 3.2"."""
    provider = settings.get("ai_provider", DEFAULT_PROVIDER)
    if provider == "ollama":
        return f"Ollama · {ollama.label(settings.get('ollama_model', ollama.DEFAULT_MODEL))}"
    return PROVIDERS.get(provider, PROVIDERS[DEFAULT_PROVIDER])[0]


def reply(user_id, settings, conversation, message):
    """Answer with the chosen provider. Returns (text, used) where used says who answered."""
    provider = settings.get("ai_provider", DEFAULT_PROVIDER)
    model = settings.get("ollama_model", ollama.DEFAULT_MODEL)
    local = {"provider": "ollama", "model": model, "label": f"Ollama · {ollama.label(model)}"}

    if provider == "ollama":
        return ollama.generate_reply(user_id, settings, conversation, message, model), dict(local, fallback=False)

    if provider == "gemini":
        problem = ai.configuration_problem()
        if problem:
            raise ai.GeminiError("not_configured", problem)
        if not gemini_online():
            raise ai.GeminiError("offline", OFFLINE_MESSAGE)
        return ai.generate_reply(user_id, settings, conversation, message), {"provider": "gemini", "label": "Gemini", "fallback": False}

    # Automatic
    reason = None
    if ai.configuration_problem():
        reason = "not_configured"
    elif not gemini_online():
        reason = "offline"
    else:
        try:
            return ai.generate_reply(user_id, settings, conversation, message), {"provider": "gemini", "label": "Gemini", "fallback": False}
        except ai.GeminiError as error:
            if error.kind not in FALLBACK_KINDS:
                raise
            reason = error.kind
    logger.info("Automatic mode: Gemini unavailable (%s), answering with Ollama.", reason)
    try:
        return ollama.generate_reply(user_id, settings, conversation, message, model), dict(local, fallback=True)
    except ai.GeminiError as error:
        if error.kind == "ollama_down":
            raise ai.GeminiError("all_down", "Gemini can't be reached right now, and the local AI (Ollama) isn't "
                                             "running. Start the Ollama app on this computer to keep chatting offline.")
        raise


def speech_available():
    """Spoken replies come from Gemini, so they need it to be set up and reachable."""
    return gemini_state() == "online"
