/* J.L. FinCore - the Chatbot Settings page. */
(function () {
  "use strict";

  const $ = (selector, scope = document) => scope.querySelector(selector);
  const $$ = (selector, scope = document) => Array.from(scope.querySelectorAll(selector));
  const base = $("[data-settings-root]").dataset.base;
  const csrf = $('[name="csrf_token"]').value;
  const tone = (name) => { if (window.FinSound) window.FinSound.play(name); };

  async function post(path, fields) {
    const body = fields instanceof FormData ? fields : new FormData();
    if (!(fields instanceof FormData)) Object.entries(fields || {}).forEach(([key, value]) => body.append(key, value));
    if (!body.has("csrf_token")) body.append("csrf_token", csrf);
    const response = await fetch(path, { method: "POST", body });
    if (response.redirected) { window.location.href = response.url; return null; }
    return response;
  }

  function announceIdentity(data) {
    document.dispatchEvent(new CustomEvent("chatbot-identity", { detail: data }));
    $("[data-bot-preview-avatar]").src = data.avatar;
    $("[data-bot-preview-name]").textContent = data.name;
    if (data.provider_label) $("[data-provider-current]").textContent = data.provider_label;
  }

  /* ---------- AI provider ---------- */
  const providerPanel = $("[data-provider-panel]");
  const modelField = $("[data-provider-model]");
  const showModelField = () => { modelField.hidden = $("[name=ai_provider]:checked").value === "gemini"; };
  $$("[name=ai_provider]").forEach((radio) => radio.addEventListener("change", showModelField));
  showModelField();

  async function checkProviders() {
    const setRow = (name, state, text) => {
      $(`[data-${name}-dot]`).className = "provider-dot is-" + state;
      $(`[data-${name}-text]`).textContent = text;
    };
    setRow("gemini", "checking", "Checking…");
    setRow("ollama", "checking", "Checking…");
    try {
      const response = await fetch(providerPanel.dataset.statusUrl);
      if (response.redirected) { window.location.href = response.url; return; }
      const data = await response.json();
      const gemini = { online: ["ok", "Online"], offline: ["off", "Offline: no internet connection"],
                       not_configured: ["off", "Not set up: no API key in .env"] }[data.gemini];
      setRow("gemini", gemini[0], gemini[1]);
      const installed = Object.values(data.models).filter((model) => model.installed).map((model) => model.label);
      if (!data.ollama_running) setRow("ollama", "off", "Not running: start the Ollama app");
      else setRow("ollama", installed.length ? "ok" : "off", "Running · " + (installed.join(" and ") || "neither model installed"));
      $$("#ollama_model option").forEach((option) => {
        const model = data.models[option.value];
        option.textContent = model.label + (data.ollama_running && !model.installed ? " (not installed)" : "");
        option.disabled = data.ollama_running && !model.installed;
      });
    } catch (error) {
      setRow("gemini", "off", "Could not check");
      setRow("ollama", "off", "Could not check");
    }
  }
  /* A switch made from the assistant panel (for example "Switch to Ollama") shows here too. */
  document.addEventListener("chatbot-identity", (event) => {
    if (!event.detail.provider) return;
    const radio = $(`[name=ai_provider][value="${event.detail.provider}"]`);
    if (radio) radio.checked = true;
    $("[data-provider-current]").textContent = event.detail.provider_label;
    showModelField();
  });
  $("[data-provider-refresh]").addEventListener("click", checkProviders);
  $("[data-leaf=ai-provider]").addEventListener("click", checkProviders);
  if (window.location.hash === "#ai-provider") checkProviders();

  /* ---------- Tabs ---------- */
  const tabs = $$("[data-tab]");
  function openTab(name, moveFocus) {
    tabs.forEach((tab) => {
      const active = tab.dataset.tab === name;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      $("#panel-" + tab.dataset.tab).hidden = !active;
      if (active && moveFocus) tab.focus();
    });
    window.history.replaceState(null, "", "#" + name);
  }
  tabs.forEach((tab, position) => {
    tab.addEventListener("click", () => openTab(tab.dataset.tab, false));
    tab.addEventListener("keydown", (event) => {
      const last = tabs.length - 1;
      const next = { ArrowRight: position === last ? 0 : position + 1, ArrowLeft: position === 0 ? last : position - 1, Home: 0, End: last }[event.key];
      if (next !== undefined) { event.preventDefault(); openTab(tabs[next].dataset.tab, true); }
    });
  });
  function openTabFromAddress() {
    const name = window.location.hash.slice(1);
    if (tabs.some((tab) => tab.dataset.tab === name)) openTab(name, false);
  }
  window.addEventListener("hashchange", openTabFromAddress);
  openTabFromAddress();

  /* ---------- Saving, with saved and unsaved states ---------- */
  function setPill(form, saved) {
    const pill = $("[data-state]", form);
    pill.classList.toggle("is-saved", saved);
    pill.classList.toggle("is-unsaved", !saved);
    pill.textContent = saved ? "Saved" : "Not saved yet";
  }

  $$("[data-settings-form]").forEach((form) => {
    const status = $("[data-status]", form);
    form.addEventListener("input", () => setPill(form, false));
    form.addEventListener("change", () => setPill(form, false));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = event.submitter;
      if (button) button.classList.add("is-loading");
      try {
        const response = await post(form.action, new FormData(form));
        if (!response) return;
        const data = await response.json();
        status.textContent = data.ok ? data.message : data.error;
        status.classList.toggle("is-error", !data.ok);
        if (data.ok) { setPill(form, true); announceIdentity(data); }
        tone(data.ok ? "success" : "error");
      } catch (error) {
        status.textContent = "That could not be saved. Please try again.";
        status.classList.add("is-error");
      }
      if (button) button.classList.remove("is-loading");
    });
  });

  /* ---------- Identity preview ---------- */
  const nameField = $("#bot_name");
  const addressField = $("#user_address");
  nameField.addEventListener("input", () => { $("[data-bot-preview-name]").textContent = nameField.value || "Your assistant"; });
  addressField.addEventListener("input", () => { $("[data-bot-preview-address]").textContent = addressField.value.trim() ? ", " + addressField.value.trim() : ""; });
  const hasUpload = () => !$("[data-avatar-remove]").hidden;
  $$("[name=avatar_choice]").forEach((radio) => radio.addEventListener("change", () => {
    if (!hasUpload()) $("[data-bot-preview-avatar]").src = radio.dataset.avatarSrc;
  }));

  /* ---------- Avatar upload ---------- */
  const avatarStatus = $("[data-avatar-status]");
  const upload = $("[data-avatar-upload]");
  function showAvatarResult(data) {
    avatarStatus.textContent = data.ok ? data.message : data.error;
    avatarStatus.classList.toggle("is-error", !data.ok);
  }
  upload.addEventListener("change", async () => {
    if (!upload.files[0]) return;
    const body = new FormData();
    body.append("avatar", upload.files[0]);
    upload.value = "";
    try {
      const response = await post(base + "/avatar", body);
      if (!response) return;
      const data = await response.json();
      showAvatarResult(data);
      if (data.ok) { $("[data-avatar-remove]").hidden = false; announceIdentity(data); }
      tone(data.ok ? "success" : "error");
    } catch (error) { showAvatarResult({ ok: false, error: "That image could not be uploaded." }); }
  });
  $("[data-avatar-remove]").addEventListener("click", async () => {
    try {
      const response = await post(base + "/avatar/remove", {});
      if (!response) return;
      const data = await response.json();
      showAvatarResult(data);
      if (data.ok) { $("[data-avatar-remove]").hidden = true; announceIdentity(data); }
      tone(data.ok ? "delete" : "error");
    } catch (error) { showAvatarResult({ ok: false, error: "That could not be removed." }); }
  });

  /* ---------- Personality ---------- */
  const personality = $("[data-personality-form]");
  const sampleOut = $("[data-preset-sample]");
  const instructions = $("#custom_instructions");
  const counter = $("#instructions-count");
  const showSample = () => { sampleOut.textContent = $("[name=preset]:checked", personality).dataset.sample; };
  const showCount = () => { counter.textContent = instructions.value.length + " / " + instructions.maxLength; };
  $$("[name=preset]", personality).forEach((radio) => radio.addEventListener("change", showSample));
  instructions.addEventListener("input", showCount);
  showSample();
  showCount();
  $("[data-clear-instructions]").addEventListener("click", () => {
    instructions.value = "";
    showCount();
    setPill(personality, false);
    instructions.focus();
  });
  $("[data-preview-style]").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const status = $("[data-status]", personality);
    button.classList.add("is-loading");
    try {
      const response = await post(base + "/preview-style", { preset: $("[name=preset]:checked", personality).value, custom_instructions: instructions.value });
      if (response) {
        const data = await response.json();
        if (data.ok) { sampleOut.textContent = data.text; status.textContent = ""; }
        else { status.textContent = data.error; status.classList.add("is-error"); }
      }
    } catch (error) { status.textContent = "The preview could not be loaded."; status.classList.add("is-error"); }
    button.classList.remove("is-loading");
  });

  /* ---------- Voice ---------- */
  const rate = $("#speech_rate");
  rate.addEventListener("input", () => { $("[data-rate-label]").textContent = Number(rate.value).toFixed(2) + "×"; });
  let previewAudio = null;
  $("[data-voice-preview]").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const status = $("[data-status]", button.closest("form"));
    button.classList.add("is-loading");
    status.classList.remove("is-error");
    status.textContent = "";
    try {
      const response = await post(base + "/voice-preview", { voice: $("#voice").value });
      if (response) {
        if (response.headers.get("Content-Type").startsWith("audio/")) {
          if (previewAudio) previewAudio.pause();
          previewAudio = new Audio(URL.createObjectURL(await response.blob()));
          previewAudio.playbackRate = Number(rate.value);
          if (window.FinSound) {
            window.FinSound.setBusy("voice-preview", true);
            previewAudio.onended = previewAudio.onpause = () => window.FinSound.setBusy("voice-preview", false);
          }
          await previewAudio.play();
        } else {
          const data = await response.json();
          status.textContent = data.error;
          status.classList.add("is-error");
        }
      }
    } catch (error) { status.textContent = "The preview could not be played."; status.classList.add("is-error"); }
    button.classList.remove("is-loading");
  });

  /* ---------- Memory ---------- */
  const toggle = $("[data-memory-toggle]");
  $("#memory_enabled").addEventListener("change", () => toggle.submit());
  const clearDialog = $("[data-clear-memories]");
  document.addEventListener("click", (event) => {         // the list below is redrawn, so this is not tied to one button
    if (event.target.closest("[data-open-clear]")) clearDialog.showModal();
  });

  /* Memories are extracted a few seconds after a reply, so the list is fetched again then. */
  const memoryList = $("[data-memories-list]");
  async function refreshMemories() {
    if ($("details[open]", memoryList)) return;       // never disturb an edit in progress
    try {
      const response = await fetch(memoryList.dataset.src);
      if (response.ok && !response.redirected) memoryList.innerHTML = await response.text();
    } catch (error) { /* the list on screen stays as it is */ }
  }
  document.addEventListener("chatbot-replied", () => [4000, 10000, 20000].forEach((delay) => setTimeout(refreshMemories, delay)));
  $("[data-leaf=saved-memories]").addEventListener("click", refreshMemories);

  /* ---------- Conversation history: the same records as the assistant panel ---------- */
  const historyList = $("[data-history-list]");
  const historyError = $("[data-history-error]");
  const historyClear = $("[data-history-clear]");
  const confirmBox = $("[data-history-confirm]");
  const tellAssistant = (detail) => document.dispatchEvent(new CustomEvent("chatbot-history-changed", { detail }));
  const iconCopy = (name) => $(`[data-chat-icon="${name}"]`).content.cloneNode(true);

  function askFirst(title, text, action) {
    $("[data-history-confirm-title]").textContent = title;
    $("[data-history-confirm-text]").textContent = text;
    confirmBox.showModal();
    const yes = $("[data-history-confirm-yes]"), no = $("[data-history-confirm-no]");
    const done = () => { yes.onclick = null; no.onclick = null; confirmBox.close(); };
    no.onclick = done;
    yes.onclick = () => { done(); action(); };
  }

  async function historyAction(path, fields, detail) {
    historyError.textContent = "";
    try {
      const response = await post(base.replace(/\/settings$/, "") + path, fields);
      if (!response) return false;
      const data = await response.json();
      if (!data.ok) { historyError.textContent = data.error; tone("error"); return false; }
      tone(detail.cleared ? "delete-bulk" : detail.deleted ? "delete" : "success");
      tellAssistant(detail);
      await loadHistory();
      return true;
    } catch (error) {
      historyError.textContent = "That could not be done. Please try again.";
      return false;
    }
  }

  function iconButton(icon, label, handler, danger) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "icon-btn" + (danger ? " danger" : "");
    button.title = label.split(":")[0];
    button.setAttribute("aria-label", label);
    button.append(iconCopy(icon));
    button.addEventListener("click", handler);
    return button;
  }

  function historyRow(item) {
    const row = document.createElement("div");
    row.className = "memory-item";
    const line = document.createElement("div");
    line.className = "memory-row history-row";
    const details = document.createElement("div");
    const title = document.createElement("strong");
    title.className = "history-title";
    title.textContent = item.title;
    const preview = document.createElement("p");
    preview.className = "history-preview";
    preview.textContent = item.preview.replace(/[*_#`|]/g, "").replace(/\s+/g, " ").trim();
    const when = document.createElement("span");
    when.className = "memory-date";
    when.textContent = new Date(item.updated_at).toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
    details.append(title, preview, when);

    const actions = document.createElement("div");
    actions.className = "memory-actions";
    const open = document.createElement("button");
    open.type = "button";
    open.className = "btn btn-sm";
    open.textContent = "Open";
    open.setAttribute("aria-label", `Open conversation: ${item.title}`);
    open.addEventListener("click", () => document.dispatchEvent(new CustomEvent("chatbot-open-conversation", { detail: { id: item.id } })));

    const rename = () => {
      const form = document.createElement("form");
      form.className = "chat-rename";
      const field = document.createElement("input");
      field.className = "input";
      field.value = item.title;
      field.maxLength = 80;
      field.setAttribute("aria-label", "New conversation name");
      const save = document.createElement("button");
      save.type = "submit";
      save.className = "btn btn-sm";
      save.textContent = "Save";
      form.append(field, save);
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        historyAction(`/conversations/${item.id}/rename`, { title: field.value }, {});
      });
      row.replaceChildren(form);
      field.select();
    };
    const remove = () => askFirst("Delete this conversation?", `\u201c${item.title}\u201d will be permanently removed.`,
      () => historyAction(`/conversations/${item.id}/delete`, {}, { deleted: item.id }));

    actions.append(open, iconButton("edit", `Rename: ${item.title}`, rename), iconButton("trash", `Delete: ${item.title}`, remove, true));
    line.append(details, actions);
    row.append(line);
    return row;
  }

  async function loadHistory() {
    try {
      const response = await fetch(base.replace(/\/settings$/, "") + "/conversations");
      if (response.redirected) { window.location.href = response.url; return; }
      const data = await response.json();
      historyList.replaceChildren(...data.conversations.map(historyRow));
      historyClear.hidden = !data.conversations.length;
      if (!data.conversations.length) {
        const empty = document.createElement("p");
        empty.className = "muted small";
        empty.textContent = "No conversations yet.";
        historyList.append(empty);
      }
    } catch (error) {
      historyError.textContent = "Your conversations could not be loaded. Please try again.";
    }
  }

  historyClear.addEventListener("click", () => askFirst("Clear all conversations?",
    "Every saved conversation will be permanently deleted. Saved memories are managed separately.",
    () => historyAction("/conversations/clear", { confirm: "yes" }, { cleared: true })));
  ["chatbot-replied", "chatbot-history-updated"].forEach((name) => document.addEventListener(name, loadHistory));
  $("[data-leaf=conversation-history]").addEventListener("click", loadHistory);
  loadHistory();
})();
