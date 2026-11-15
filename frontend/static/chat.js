/* J.L. FinCore - the floating assistant: conversations, spoken replies and voice input. */
(function () {
  "use strict";

  const root = document.querySelector("[data-chat]");
  if (!root) return;

  const $ = (selector, scope = root) => scope.querySelector(selector);
  const $$ = (selector, scope = root) => Array.from(scope.querySelectorAll(selector));
  const base = root.dataset.base;
  const panel = $("[data-chat-panel]");
  const launcher = $("[data-chat-launcher]");
  const log = $("[data-chat-log]");
  const input = $("[data-chat-input]");
  const welcome = $("[data-chat-welcome]");
  const errorBox = $("[data-chat-error]");
  const statusLabel = $("[data-chat-status]");
  const historyView = $("[data-chat-history-view]");
  const historyList = $("[data-chat-history-list]");
  const historyButton = $("[data-chat-history]");
  let ready = root.dataset.ready === "yes";
  const tone = (name) => { if (window.FinSound) window.FinSound.play(name); };
  const audioInUse = (reason, active) => { if (window.FinSound) window.FinSound.setBusy(reason, active); };
  const STORE_KEY = "fincore-chat-" + root.dataset.owner;   // one account never sees another's draft

  let conversationId = null;
  let oldestId = null;
  let sending = false;

  /* ---------- Remembered between pages (this browser tab only) ---------- */
  function readState() {
    try { return JSON.parse(window.sessionStorage.getItem(STORE_KEY)) || {}; } catch (error) { return {}; }
  }
  function saveState() {
    try {
      window.sessionStorage.setItem(STORE_KEY, JSON.stringify({ open: !panel.hidden, conversationId, draft: input.value }));
    } catch (error) { /* storage is optional */ }
  }

  /* ---------- Talking to the server ---------- */
  async function request(path, fields, options = {}) {
    let settings = {};
    if (fields) {
      const body = fields instanceof FormData ? fields : new FormData();
      if (!(fields instanceof FormData)) Object.entries(fields).forEach(([key, value]) => body.append(key, value));
      body.append("csrf_token", $("[data-chat-csrf]").value);
      settings = { method: "POST", body };
    }
    const response = await fetch(base + path, settings);
    if (response.redirected) { window.location.href = response.url; throw new Error("signed out"); }
    if (options.binary && response.ok) return response;
    let data;
    try { data = await response.json(); } catch (error) { throw new Error("The assistant is unavailable right now. Please try again."); }
    if (!data.ok) { const failure = new Error(data.error); failure.kind = data.kind; throw failure; }
    return data;
  }

  function showError(message, retry, action) {
    errorBox.textContent = message;
    const addButton = (label, handler) => {
      const button = document.createElement("button");
      button.type = "button"; button.className = "btn btn-sm"; button.textContent = label;
      button.addEventListener("click", handler);
      errorBox.append(button);
    };
    if (action) addButton(action.label, action.run);
    if (retry) addButton("Try again", retry);
    errorBox.hidden = false;
  }

  /* Offline with Gemini chosen: one click switches to the local model and sends again. */
  async function switchToOllama() {
    clearError();
    try {
      const data = await request("/settings/provider", { ai_provider: "ollama" });
      document.dispatchEvent(new CustomEvent("chatbot-identity", { detail: data }));
      send(input.value.trim());
    } catch (error) { showError(error.message); }
  }
  function clearError() { errorBox.hidden = true; errorBox.textContent = ""; }

  function setStatus(text, kind) {
    statusLabel.textContent = text;
    statusLabel.className = "chat-status is-" + kind;
  }

  /* ---------- Safe Markdown: builds page elements directly and never uses HTML ---------- */
  function addInline(parent, text) {
    const pattern = /(\*\*[^*]+\*\*|__[^_]+__|\*[^*\s][^*]*\*|`[^`]+`)/g;
    let last = 0, match;
    while ((match = pattern.exec(text))) {
      if (match.index > last) parent.append(text.slice(last, match.index));
      const token = match[0];
      let element;
      if (token.startsWith("**") || token.startsWith("__")) { element = document.createElement("strong"); element.textContent = token.slice(2, -2); }
      else if (token.startsWith("`")) { element = document.createElement("code"); element.textContent = token.slice(1, -1); }
      else { element = document.createElement("em"); element.textContent = token.slice(1, -1); }
      parent.append(element);
      last = match.index + token.length;
    }
    if (last < text.length) parent.append(text.slice(last));
  }

  function tableCells(line) {
    return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
  }

  function renderMarkdown(target, source) {
    const lines = source.replace(/\r/g, "").split("\n");
    let index = 0;
    const element = (name) => document.createElement(name);
    while (index < lines.length) {
      const line = lines[index];
      if (!line.trim()) { index += 1; continue; }

      if (line.trim().startsWith("```")) {
        const pre = element("pre"), code = [];
        index += 1;
        while (index < lines.length && !lines[index].trim().startsWith("```")) { code.push(lines[index]); index += 1; }
        index += 1;
        pre.textContent = code.join("\n");
        target.append(pre);
        continue;
      }
      const heading = line.match(/^#{1,6}\s+(.*)/);
      if (heading) { const h = element("h4"); addInline(h, heading[1]); target.append(h); index += 1; continue; }

      if (line.includes("|") && index + 1 < lines.length && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[index + 1]) && lines[index + 1].includes("-")) {
        const wrap = element("div"), table = element("table"), head = element("tr");
        wrap.className = "chat-table"; wrap.tabIndex = 0;
        tableCells(line).forEach((cell) => { const th = element("th"); th.scope = "col"; addInline(th, cell); head.append(th); });
        const thead = element("thead"), tbody = element("tbody");
        thead.append(head);
        index += 2;
        while (index < lines.length && lines[index].includes("|") && lines[index].trim()) {
          const row = element("tr");
          tableCells(lines[index]).forEach((cell) => { const td = element("td"); addInline(td, cell); row.append(td); });
          tbody.append(row);
          index += 1;
        }
        table.append(thead, tbody); wrap.append(table); target.append(wrap);
        continue;
      }
      const listKind = /^\s*[-*+]\s+/.test(line) ? "ul" : /^\s*\d+[.)]\s+/.test(line) ? "ol" : null;
      if (listKind) {
        const list = element(listKind);
        const itemPattern = listKind === "ul" ? /^\s*[-*+]\s+/ : /^\s*\d+[.)]\s+/;
        while (index < lines.length && itemPattern.test(lines[index])) {
          const item = element("li");
          addInline(item, lines[index].replace(itemPattern, ""));
          list.append(item);
          index += 1;
        }
        target.append(list);
        continue;
      }
      const paragraph = element("p"), text = [];
      while (index < lines.length && lines[index].trim() && !/^\s*([-*+]\s|\d+[.)]\s|#{1,6}\s|```)/.test(lines[index])
             && !(lines[index].includes("|") && index + 1 < lines.length && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[index + 1]))) {
        text.push(lines[index]);
        index += 1;
      }
      if (!text.length) { text.push(lines[index]); index += 1; }
      addInline(paragraph, text.join(" "));
      target.append(paragraph);
    }
  }

  /* ---------- Showing messages ---------- */
  function timeLabel(value) {
    const when = new Date(value);
    const sameDay = when.toDateString() === new Date().toDateString();
    return when.toLocaleString(undefined, sameDay ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  }

  function createMessage(message) {
    const wrap = document.createElement("article");
    wrap.className = "chat-message is-" + message.role;
    const bubble = document.createElement("div");
    bubble.className = "chat-bubble";
    if (message.role === "assistant") renderMarkdown(bubble, message.content); else bubble.textContent = message.content;
    const meta = document.createElement("div");
    meta.className = "chat-meta";
    const time = document.createElement("time");
    time.dateTime = message.created_at;
    time.textContent = timeLabel(message.created_at);
    meta.append(time);
    if (message.role === "assistant" && message.id && ready) {
      const listen = document.createElement("button");
      listen.type = "button"; listen.textContent = "Listen";
      listen.setAttribute("aria-label", "Read this reply aloud");
      listen.addEventListener("click", () => speech.play(message.id));
      meta.append(listen);
    }
    wrap.append(bubble, meta);
    return wrap;
  }

  function scrollDown() { log.scrollTop = log.scrollHeight; }

  function showMessages(messages, prepend) {
    welcome.hidden = true;
    welcome.style.display = "none";
    const fragment = document.createDocumentFragment();
    messages.forEach((message) => fragment.append(createMessage(message)));
    if (prepend) {
      const height = log.scrollHeight;
      const anchor = $("[data-chat-more]");
      anchor.after(fragment);
      log.scrollTop = log.scrollHeight - height;
    } else {
      log.append(fragment);
      scrollDown();
    }
  }

  function resetLog() {
    $$(".chat-message, [data-chat-more]", log).forEach((item) => item.remove());
    welcome.hidden = false;
    welcome.style.display = "";
    oldestId = null;
  }

  function addLoadMore() {
    const button = document.createElement("button");
    button.type = "button"; button.className = "btn btn-sm chat-more"; button.textContent = "Load earlier messages";
    button.dataset.chatMore = "";
    button.addEventListener("click", () => loadEarlier(button));
    log.prepend(button);
  }

  async function loadEarlier(button) {
    button.disabled = true;
    try {
      const data = await request(`/conversations/${conversationId}?before=${oldestId}`);
      if (data.messages.length) { oldestId = data.messages[0].id; showMessages(data.messages, true); }
      if (!data.has_more) button.remove(); else button.disabled = false;
      return true;
    } catch (error) {
      button.disabled = false;
      showError(error.message);
      return false;
    }
  }

  async function openConversation(id) {
    clearError();
    speech.stop();
    try {
      const data = await request(`/conversations/${id}`);
      resetLog();
      conversationId = data.id;
      if (data.messages.length) { oldestId = data.messages[0].id; showMessages(data.messages); }
      if (data.has_more) addLoadMore();
      scrollDown();
    } catch (error) {
      if (error.kind) { conversationId = null; resetLog(); }   // it no longer exists
      else showError(error.message);                            // a network problem: keep this conversation
    }
    saveState();
  }

  function newConversation() {
    tone("chat-new");
    speech.stop();
    conversationId = null;
    resetLog();
    clearError();
    closeHistory();
    saveState();
    input.focus();
  }

  /* ---------- Sending ---------- */
  function showThinking() {
    const wrap = document.createElement("div");
    wrap.className = "chat-message is-assistant";
    wrap.dataset.chatThinking = "";
    wrap.innerHTML = '<div class="chat-bubble chat-thinking" aria-label="Thinking"><i></i><i></i><i></i></div>';
    log.append(wrap);
    scrollDown();
    return wrap;
  }

  async function send(text) {
    if (sending || !ready || !text) return;
    sending = true;
    tone("chat-send");
    clearError();
    speech.stop();
    closeHistory();
    input.value = "";
    resizeInput();
    saveState();
    const pending = createMessage({ role: "user", content: text, created_at: new Date().toISOString() });
    welcome.hidden = true;
    welcome.style.display = "none";
    log.append(pending);
    const thinking = showThinking();
    setStatus("Thinking", "busy");
    $("[data-chat-send]").disabled = true;
    try {
      const fields = { text };
      if (conversationId) fields.conversation_id = conversationId;
      const data = await request("/message", fields);
      conversationId = data.conversation_id;
      pending.remove();
      thinking.remove();
      showMessages(data.messages);
      if (oldestId === null) oldestId = data.messages[0].id;
      setStatus("Ready", "ready");
      if (data.note) {
        const note = document.createElement("span");
        note.className = "chat-answered-by";
        note.textContent = data.note;
        [...log.querySelectorAll(".chat-message.is-assistant .chat-meta")].pop().append(note);
      }
      saveState();
      document.dispatchEvent(new Event("chatbot-replied"));
      tone("chat-receive");
      if (data.speak) speech.play(data.messages[1].id, true);
    } catch (error) {
      pending.remove();
      thinking.remove();
      if (!log.querySelector(".chat-message")) { welcome.hidden = false; welcome.style.display = ""; }
      input.value = text;       // nothing typed is lost
      resizeInput();
      setStatus(error.kind === "auth" || error.kind === "not_configured" ? "Not available" : "Ready", error.kind === "auth" || error.kind === "not_configured" ? "off" : "ready");
      showError(error.message, () => send(input.value.trim()),
                error.kind === "offline" ? { label: "Switch to Ollama", run: switchToOllama } : null);
      tone("error");
      saveState();
    }
    sending = false;
    $("[data-chat-send]").disabled = !ready;
  }

  function resizeInput() {
    input.style.height = "auto";
    const needed = input.scrollHeight + input.offsetHeight - input.clientHeight;
    input.style.height = Math.min(needed, 130) + "px";
    input.style.overflowY = needed > 130 ? "auto" : "hidden";
  }

  $("[data-chat-form]").addEventListener("submit", (event) => { event.preventDefault(); send(input.value.trim()); });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); send(input.value.trim()); }
  });
  input.addEventListener("input", () => { resizeInput(); saveState(); });
  $$("[data-chat-suggest]").forEach((button) => button.addEventListener("click", () => send(button.textContent)));

  /* ---------- Opening and closing ---------- */
  function openPanel() {
    panel.hidden = false;
    panel.classList.remove("is-closing");
    root.classList.add("is-open");
    launcher.setAttribute("aria-expanded", "true");
    saveState();
    scrollDown();
    input.focus({ preventScroll: true });
  }
  function closePanel() {
    tone("chat-close");
    root.classList.remove("is-open");
    launcher.setAttribute("aria-expanded", "false");
    panel.style.animation = "";
    panel.classList.add("is-closing");
    const finish = () => { panel.hidden = true; panel.classList.remove("is-closing"); saveState(); };
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) finish(); else setTimeout(finish, 160);
    launcher.focus();
  }
  launcher.addEventListener("click", () => {
    if (panel.hidden) { tone("chat-open"); openPanel(); } else closePanel();
  });
  $("[data-chat-close]").addEventListener("click", closePanel);
  panel.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$("[data-chat-confirm]").open) { event.stopPropagation(); closePanel(); }
  });
  $("[data-chat-new]").addEventListener("click", newConversation);

  /* ---------- Confirmations ---------- */
  function confirmAction(title, text, action) {
    const dialog = $("[data-chat-confirm]");
    $("[data-chat-confirm-title]").textContent = title;
    $("[data-chat-confirm-text]").textContent = text;
    dialog.showModal();
    const yes = $("[data-chat-confirm-yes]"), no = $("[data-chat-confirm-no]");
    const done = () => { yes.onclick = null; no.onclick = null; dialog.close(); };
    no.onclick = done;
    yes.onclick = () => { done(); action(); };
  }

  /* ---------- Conversation history ---------- */
  function closeHistory() {
    historyView.hidden = true;
    log.hidden = false;
    historyButton.setAttribute("aria-expanded", "false");
  }

  function historyRow(item) {
    const row = document.createElement("li");
    if (item.id === conversationId) row.className = "is-current";
    const open = document.createElement("button");
    open.type = "button"; open.className = "chat-history-open";
    const title = document.createElement("strong"); title.textContent = item.title;
    const when = document.createElement("span"); when.textContent = timeLabel(item.updated_at);
    open.append(title, when);
    open.addEventListener("click", async () => { closeHistory(); await openConversation(item.id); input.focus(); });

    const action = (label, icon, handler, danger) => {
      const button = document.createElement("button");
      button.type = "button"; button.className = "icon-btn" + (danger ? " danger" : "");
      button.setAttribute("aria-label", `${label}: ${item.title}`); button.title = label;
      button.append(document.querySelector(`[data-chat-icon="${icon}"]`).content.cloneNode(true));
      button.addEventListener("click", handler);
      return button;
    };

    const startRename = () => {
      const form = document.createElement("form");
      form.className = "chat-rename";
      const field = document.createElement("input");
      field.className = "input"; field.value = item.title; field.maxLength = 80;
      field.setAttribute("aria-label", "New conversation name");
      const save = document.createElement("button");
      save.type = "submit"; save.className = "btn btn-sm"; save.textContent = "Save";
      form.append(field, save);
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        try { await request(`/conversations/${item.id}/rename`, { title: field.value }); tone("success"); loadHistory(); announceHistory(); }
        catch (error) { showError(error.message); }
      });
      row.replaceChildren(form);
      field.select();
    };
    const remove = () => confirmAction("Delete this conversation?", `“${item.title}” will be permanently removed.`, async () => {
      try {
        await request(`/conversations/${item.id}/delete`, {});
        tone("delete");
        if (item.id === conversationId) { conversationId = null; resetLog(); saveState(); }
        loadHistory();
        announceHistory();
      } catch (error) { showError(error.message); }
    });
    row.append(open, action("Rename", "edit", startRename), action("Delete", "trash", remove, true));
    return row;
  }

  async function loadHistory() {
    historyList.textContent = "";
    try {
      const data = await request("/conversations");
      if (!data.conversations.length) {
        const empty = document.createElement("li");
        empty.className = "chat-history-empty"; empty.textContent = "No conversations yet.";
        historyList.append(empty);
      }
      data.conversations.forEach((item) => historyList.append(historyRow(item)));
    } catch (error) { showError(error.message); }
  }

  historyButton.addEventListener("click", () => {
    if (historyView.hidden) {
      historyView.hidden = false;
      log.hidden = true;
      historyButton.setAttribute("aria-expanded", "true");
      loadHistory();
    } else { closeHistory(); }
  });
  $("[data-chat-clear]").addEventListener("click", () => confirmAction("Clear all conversations?", "Every saved conversation will be permanently deleted. Saved memories are managed separately in Chatbot Settings.", async () => {
    try {
      await request("/conversations/clear", { confirm: "yes" });
      tone("delete-bulk");
      conversationId = null; resetLog(); saveState(); loadHistory(); announceHistory();
    } catch (error) { showError(error.message); }
  }));

  /* ---------- Spoken replies ---------- */
  const voiceBar = $("[data-chat-voicebar]");
  const voiceLabel = $("[data-chat-voice-label]");
  const playButton = $("[data-chat-play]");
  const pauseButton = $("[data-chat-pause]");

  const speech = {
    run: 0, audio: null, url: null,

    show(label) { voiceBar.hidden = false; voiceLabel.textContent = label; },
    hide() { voiceBar.hidden = true; voiceBar.classList.remove("is-paused"); playButton.hidden = true; audioInUse("speech", false); },

    release() {
      if (this.audio) { this.audio.pause(); this.audio.onended = null; this.audio = null; }
      if (this.url) { URL.revokeObjectURL(this.url); this.url = null; }
    },
    stop() { this.run += 1; this.release(); this.hide(); },

    setPauseIcon(paused) {
      pauseButton.setAttribute("aria-label", paused ? "Resume speech" : "Pause speech");
      pauseButton.title = paused ? "Resume" : "Pause";
      $("path", pauseButton).setAttribute("d", paused ? "M7 4.5v15l12-7.5-12-7.5Z" : "M9 5v14M15 5v14");
    },

    async fetchChunk(messageId, chunk) {
      const response = await request("/speak", { message_id: messageId, chunk }, { binary: true });
      return { blob: await response.blob(), total: Number(response.headers.get("X-Speech-Chunks") || 1) };
    },

    async play(messageId, automatic) {
      this.stop();
      const run = this.run;
      this.show("Preparing speech");
      pauseButton.hidden = true;
      try {
        let chunk = 0, current = await this.fetchChunk(messageId, 0);
        while (run === this.run) {
          // The next part is requested early so there is no gap between parts.
          const next = chunk + 1 < current.total ? this.fetchChunk(messageId, chunk + 1) : null;
          await this.playBlob(current.blob, run, automatic && chunk === 0);
          if (run !== this.run || !next) break;
          current = await next;
          chunk += 1;
        }
        if (run === this.run) this.hide();
      } catch (error) {
        if (run === this.run) {
          this.release(); this.hide();
          if (error.message !== "signed out") showError("The reply is written above, but it could not be spoken. " + error.message);
        }
      }
    },

    playBlob(blob, run, automatic) {
      return new Promise((resolve, reject) => {
        this.release();
        this.url = URL.createObjectURL(blob);
        const audio = new Audio(this.url);
        audio.playbackRate = Number(root.dataset.rate) || 1;
        audio.preservesPitch = true;
        this.audio = audio;
        audio.onended = resolve;
        audio.onerror = () => reject(new Error("The audio could not be played."));
        const started = () => { audioInUse("speech", true); this.show("Speaking"); pauseButton.hidden = false; playButton.hidden = true; voiceBar.classList.remove("is-paused"); this.setPauseIcon(false); };
        audio.play().then(started).catch((error) => {
          if (error.name !== "NotAllowedError") { reject(error); return; }
          this.show(automatic ? "Your browser blocked automatic playback" : "Ready to play");
          playButton.hidden = false;
          playButton.onclick = () => { if (run === this.run) audio.play().then(started).catch(reject); };
        });
      });
    },

    togglePause() {
      if (!this.audio) return;
      if (this.audio.paused) { this.audio.play(); this.show("Speaking"); voiceBar.classList.remove("is-paused"); this.setPauseIcon(false); }
      else { this.audio.pause(); this.show("Paused"); voiceBar.classList.add("is-paused"); this.setPauseIcon(true); }
    },
  };
  pauseButton.addEventListener("click", () => speech.togglePause());
  $("[data-chat-stop]").addEventListener("click", () => speech.stop());

  /* ---------- Voice input. The microphone is on only while recording. ---------- */
  const mic = $("[data-chat-mic]");
  const recordingBar = $("[data-chat-recording]");
  const recordingText = $("[data-chat-recording-text]");
  const MAX_SECONDS = 60;
  let recorder = null, stream = null, chunks = [], tickTimer = null, seconds = 0, cancelled = false;

  function micIdle() {
    audioInUse("microphone", false);
    clearInterval(tickTimer);
    if (stream) stream.getTracks().forEach((track) => track.stop());
    stream = null; recorder = null;
    mic.setAttribute("aria-pressed", "false");
    mic.setAttribute("aria-label", "Record a voice message");
    recordingBar.hidden = true;
  }

  async function transcribeRecording(blob) {
    recordingBar.hidden = false;
    recordingText.textContent = "Understanding your words";
    mic.disabled = true;
    try {
      const body = new FormData();
      body.append("audio", blob, "voice");
      const data = await request("/transcribe", body);
      tone("chat-voice");
      input.value = input.value ? input.value.trimEnd() + " " + data.text : data.text;
      resizeInput(); saveState();
      input.focus();
    } catch (error) { showError(error.message); tone("error"); }
    recordingBar.hidden = true;
    mic.disabled = !ready;
  }

  async function startRecording() {
    clearError();
    if (!navigator.mediaDevices || !window.MediaRecorder) { showError("This browser cannot record audio. You can type instead."); return; }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (error) {
      const blocked = error.name === "NotAllowedError" || error.name === "SecurityError";
      showError(blocked ? "Microphone access was blocked. Allow it in your browser's site settings, or type instead."
        : error.name === "NotFoundError" ? "No microphone was found. You can type instead." : "The microphone could not be started.");
      return;
    }
    speech.stop();
    chunks = []; seconds = 0; cancelled = false;
    recorder = new MediaRecorder(stream);
    recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
    recorder.onstop = () => {
      const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
      chunks = [];
      micIdle();
      if (!cancelled) transcribeRecording(blob);
    };
    recorder.start();
    audioInUse("microphone", true);
    mic.setAttribute("aria-pressed", "true");
    mic.setAttribute("aria-label", "Stop recording");
    recordingBar.hidden = false;
    recordingText.textContent = "Recording. Press the microphone to finish.";
    tickTimer = setInterval(() => {
      seconds += 1;
      recordingText.textContent = `Recording ${seconds}s of ${MAX_SECONDS}s. Press the microphone to finish.`;
      if (seconds >= MAX_SECONDS && recorder) recorder.stop();
    }, 1000);
  }

  mic.addEventListener("click", () => { if (recorder) recorder.stop(); else startRecording(); });
  window.addEventListener("pagehide", () => { cancelled = true; if (recorder) recorder.stop(); speech.stop(); });

  /* ---------- Conversations opened or changed on the settings page ---------- */
  function announceHistory() { document.dispatchEvent(new Event("chatbot-history-updated")); }

  document.addEventListener("chatbot-open-conversation", async (event) => {
    if (panel.hidden) openPanel();
    closeHistory();
    await openConversation(event.detail.id);
    for (let more = $("[data-chat-more]"); more; more = $("[data-chat-more]")) {   // the complete history
      if (!(await loadEarlier(more))) break;
    }
    scrollDown();
  });
  document.addEventListener("chatbot-history-changed", (event) => {
    if (event.detail.cleared || event.detail.deleted === conversationId) {
      speech.stop();
      conversationId = null;
      resetLog();
      saveState();
    }
    if (!historyView.hidden) loadHistory();
  });

  /* ---------- Identity changes made on the settings page ---------- */
  document.addEventListener("chatbot-identity", (event) => {
    $$("[data-chat-name]").forEach((item) => { item.textContent = event.detail.name; });
    $$("[data-chat-avatar]").forEach((item) => { item.src = event.detail.avatar; });
    root.dataset.rate = event.detail.rate;
    if (event.detail.provider_label) $$("[data-chat-provider]").forEach((item) => { item.textContent = event.detail.provider_label; });
    if (event.detail.provider && event.detail.provider !== "gemini" && !ready) {
      ready = true;                         // the local model needs no Gemini key
      [input, $("[data-chat-mic]"), $("[data-chat-send]")].forEach((control) => { control.disabled = false; });
      const notice = $(".chat-config");
      if (notice) notice.hidden = true;
      setStatus("Ready", "ready");
    }
  });

  /* ---------- Carry on where the user left off ---------- */
  const saved = readState();
  if (saved.draft) { input.value = saved.draft; resizeInput(); }
  if (saved.conversationId) openConversation(saved.conversationId);
  if (saved.open) { panel.style.animation = "none"; openPanel(); }   // no opening animation on every page load
})();
