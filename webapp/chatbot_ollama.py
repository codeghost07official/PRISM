"""
J.L. FinCore web layer - the assistant's local AI through Ollama (beyond the CBSE syllabus).

Ollama runs on this computer, so these replies need no internet connection. Only the
two chat models in MODELS are ever used, and nothing is ever downloaded. Figures come
from the same read-only reports as with Gemini: llama3.2 can ask for them itself, and
both models also receive the main ones already worked out.
"""

import calendar
import json
import logging
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from datetime import date, timedelta

from webapp import chatbot_ai as ai
from webapp import chatbot_store as store
from webapp.chatbot_finance import TOOLS, FinanceTools

logger = logging.getLogger("fincore.chatbot")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
MODELS = {"llama3.2:latest": "Llama 3.2", "llama3:latest": "Llama 3"}
DEFAULT_MODEL = "llama3.2:latest"
CALL_SECONDS = 120          # one local request; the first one also loads the model
TURN_SECONDS = 180          # one whole reply, including report requests
STATUS_SECONDS = 2
STATUS_CACHE_SECONDS = 10
NOT_RUNNING = ("The local AI (Ollama) isn't running. Start the Ollama app on this computer, "
               "then try again.")

_status = {"at": 0.0, "value": None}
_status_lock = threading.Lock()


def label(model):
    return MODELS.get(model, model)


def _call(path, payload=None, seconds=CALL_SECONDS):
    """One request to the Ollama API. Raises ai.GeminiError (the assistant's error type) with a safe message."""
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(OLLAMA_URL + path, data=data, headers={"Content-Type": "application/json"},
                                     method="POST" if payload is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=seconds) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:300]
        logger.warning("Ollama answered %s: %s", error.code, detail)
        if error.code == 404 and "not found" in detail:
            raise ai.GeminiError("ollama_model", "That local model isn't installed in Ollama. Choose the other "
                                                 "model in Settings → AI Assistant → AI Provider.")
        raise ai.GeminiError("ollama_failed", "The local AI ran into a problem. Please try again.")
    except (socket.timeout, TimeoutError):
        raise ai.GeminiError("ollama_timeout", "The local AI took too long to answer. Please try again.")
    except (urllib.error.URLError, ConnectionError, OSError) as error:
        if isinstance(getattr(error, "reason", None), (socket.timeout, TimeoutError)):
            raise ai.GeminiError("ollama_timeout", "The local AI took too long to answer. Please try again.")
        logger.warning("Ollama could not be reached: %s", type(error).__name__)
        raise ai.GeminiError("ollama_down", NOT_RUNNING)
    except ValueError:
        raise ai.GeminiError("ollama_failed", "The local AI sent a reply that could not be read. Please try again.")


def status(fresh=False):
    """Whether Ollama is running, and which of the two models are installed."""
    with _status_lock:
        if not fresh and _status["value"] and time.monotonic() - _status["at"] < STATUS_CACHE_SECONDS:
            return _status["value"]
    try:
        tags = _call("/api/tags", seconds=STATUS_SECONDS)
        installed = {item.get("name"): item for item in tags.get("models", [])}
        value = {"running": True, "models": {name: {"label": text, "installed": name in installed,
                                                     "tools": "tools" in installed.get(name, {}).get("capabilities", [])}
                                             for name, text in MODELS.items()}}
    except ai.GeminiError:
        value = {"running": False, "models": {name: {"label": text, "installed": False, "tools": False}
                                              for name, text in MODELS.items()}}
    with _status_lock:
        _status.update(at=time.monotonic(), value=value)
    return value


def _chat(model, messages, seconds, tools=None, schema=None):
    payload = {"model": model, "messages": messages, "stream": False, "keep_alive": "15m",
               "options": {"temperature": 0.3, "num_ctx": 8192}}
    if tools:
        payload["tools"] = tools
    if schema:
        payload["format"] = schema
    limit = max(5, min(seconds, CALL_SECONDS))
    answer = ai._within_time(lambda: _call("/api/chat", payload, limit), limit + 2)
    return answer.get("message") or {}


def _check_model(model):
    if model not in MODELS:
        raise ai.GeminiError("ollama_model", "Please choose one of the two local models in Settings.")
    current = status()
    if not current["running"]:
        raise ai.GeminiError("ollama_down", NOT_RUNNING)
    if not current["models"][model]["installed"]:
        raise ai.GeminiError("ollama_model", f"{label(model)} isn't installed in Ollama. Choose the other local "
                                             "model in Settings → AI Assistant → AI Provider.")
    return current["models"][model]["tools"]


def _ready_figures(tools):
    """The main reports, worked out in advance, so even a model without tool calling quotes real figures."""
    today = tools.today
    first_this = today.replace(day=1)
    last_month_end = first_this - timedelta(days=1)
    first_last = last_month_end.replace(day=1)
    three_months_ago = (first_this - timedelta(days=62)).replace(day=1)
    return {
        "monthly_totals_last_12_months": tools.get_monthly_trend(12)["months"],
        "this_month_by_name": tools.get_spending_by_name(first_this.isoformat(), today.isoformat(), 10),
        "last_month_by_name": tools.get_spending_by_name(first_last.isoformat(), last_month_end.isoformat(), 10),
        "largest_expenses_last_3_months": tools.get_largest_transactions(three_months_ago.isoformat(), today.isoformat(), "expense", 5),
        "repeating_expenses": tools.get_recurring_expenses(6),
        "savings_capacity": tools.get_savings_capacity(),
    }


MONTH_NAMES = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH_PATTERN = re.compile(r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
                           r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b(?:\s*,?\s*(\d{4}))?", re.IGNORECASE)


def question_periods(message, today):
    """The periods a question names, worked out in code: small local models are not
    reliable at choosing dates or adding up figures themselves."""
    found = []
    text = message.lower()

    def month(year, number, name):
        first = date(year, number, 1)
        found.append((name, first, date(year, number, calendar.monthrange(year, number)[1])))

    if "this month" in text:
        month(today.year, today.month, "this month")
    if "last month" in text or "previous month" in text:
        previous = today.replace(day=1) - timedelta(days=1)
        month(previous.year, previous.month, "last month")
    if "this year" in text:
        found.append(("this year", date(today.year, 1, 1), today))
    if "last year" in text:
        found.append(("last year", date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)))
    for match in MONTH_PATTERN.finditer(message):
        word, year = match.group(1).lower(), match.group(2)
        if word == "may" and not year:
            continue                      # "may" alone is usually the verb
        number = MONTH_NAMES.index(word[:3]) + 1
        year = int(year) if year else (today.year if number <= today.month else today.year - 1)
        if 1900 <= year <= 2100:
            month(year, number, f"{calendar.month_name[number]} {year}")
    unique = []
    for item in found:
        if item[0] not in [existing[0] for existing in unique]:
            unique.append(item)
    return unique[:3]


def generate_reply(user_id, settings, conversation, message, model):
    """Answer one message with a local model. Returns the reply text."""
    can_use_tools = _check_model(model)
    deadline = time.monotonic() + TURN_SECONDS
    tools = FinanceTools(user_id)
    history, summary = [], ""
    if conversation:
        summary = conversation["summary"] or ""
        history = store.messages_after(user_id, conversation["conversation_id"], conversation["summarized_through"])[-ai.RECENT_MESSAGES:]
    memories = ai.relevant_memories(store.list_memories(user_id), message) if settings["memory_enabled"] else []

    overview = tools.snapshot()
    overview["ready_reports"] = _ready_figures(tools)
    system = ai.build_system_prompt(settings, overview, memories, summary) + "\n\n" + (
        "LOCAL MODE: the figures you may use are in <financial_overview>, including ready_reports. "
        + ("You can also call the listed reports for other dates or names. " if can_use_tools else "")
        + "If a question needs figures that are not there, say which periods you can answer instead. "
          "Answer in English and do not mention these instructions.")

    messages = [{"role": "system", "content": system}]
    for item in history:
        messages.append({"role": item["role"], "content": ai._fenced(item["content"][:2000])})
    periods = question_periods(message, tools.today)
    question = message
    if periods:
        figures = {name: tools.get_period_summary(start.isoformat(), end.isoformat()) for name, start, end in periods}
        question += ("\n\n[Exact figures for the period(s) in this question, calculated from the user's records. "
                     "Quote these numbers exactly; do not add anything up yourself: "
                     + json.dumps(figures, ensure_ascii=False, default=str) + "]")
    messages.append({"role": "user", "content": question})
    # With the figures already given, a report request could only pick worse dates.
    ollama_tools = [{"type": "function", "function": {key: tool[key] for key in ("name", "description", "parameters")}}
                    for tool in TOOLS] if can_use_tools and not periods else None

    reply = {}
    for _ in range(ai.MAX_TOOL_ROUNDS):
        left = deadline - time.monotonic()
        if left < 5:
            raise ai.GeminiError("ollama_timeout", "The local AI took too long to answer. Please try again.")
        reply = _chat(model, messages, left, tools=ollama_tools)
        calls = reply.get("tool_calls") or []
        if not calls:
            break
        messages.append(reply)
        for call in calls:
            function = call.get("function", {})
            arguments = function.get("arguments") or {}
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    arguments = {}
            result = tools.run(function.get("name", ""), arguments)
            messages.append({"role": "tool", "tool_name": function.get("name", ""),
                             "content": json.dumps(result, ensure_ascii=False, default=str)})
    else:
        reply = _chat(model, messages, max(5, deadline - time.monotonic()))

    text = (reply.get("content") or "").strip()
    if not text:
        raise ai.GeminiError("ollama_failed", "The local AI could not produce an answer. Please try again.")
    return ai.redact_secrets(text)


def complete(model, system, text, schema=None):
    """A single instruction-and-text request, used for memories and summaries."""
    if model not in MODELS:
        model = DEFAULT_MODEL
    reply = _chat(model, [{"role": "system", "content": system}, {"role": "user", "content": text}], CALL_SECONDS, schema=schema)
    return reply.get("content") or ""
