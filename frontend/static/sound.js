/* J.L. FinCore - interface sound effects. Every sound in the application plays through here.
   Chatbot speech does not use this file, so muting or changing volume here never affects it.
   If audio cannot play for any reason, nothing happens and the application carries on. */
(function () {
  "use strict";

  const root = document.documentElement;
  const SOUND_FOLDER = document.currentScript.dataset.folder;
  const NAMES = ["click", "nav", "open", "close", "toggle", "tab", "success", "delete", "delete-bulk", "error", "warning", "validate",
    "import", "export", "theme", "chat-open", "chat-close", "chat-send", "chat-receive", "chat-new", "chat-voice"];
  const CONFIRMATIONS = new Set(["success", "delete", "delete-bulk", "error", "warning", "validate", "import", "export", "theme", "chat-receive", "chat-voice"]);
  const MIN_GAP_MS = 90;
  const SAVE_DELAY_MS = 350;
  const INTENT_KEY = "fincore-sound-intent";
  const INTENT_LIFETIME_MS = 15000;
  const EXPORT_COOKIE = "fincore_export_done";
  const AudioEngine = window.AudioContext || window.webkitAudioContext;

  const buffers = new Map();
  const busy = new Set();          // chatbot speech, recording or a voice preview
  let enabled = root.dataset.sound !== "off";
  let volume = Number(root.dataset.soundVolume);
  if (!Number.isFinite(volume)) volume = 60;
  let context = null, master = null, current = null, lastAt = 0, preloading = null, saveTimer = 0, savePending = false, exportTimer = 0;

  function gainFor(value) { return Math.pow(value / 100, 1.5); }

  function wake() {
    if (!AudioEngine) return;
    try {
      if (!context) {
        context = new AudioEngine();
        master = context.createGain();
        master.gain.value = gainFor(volume);
        master.connect(context.destination);
      }
      if (context.state !== "running") context.resume().catch(() => {});
    } catch (error) { context = null; }
  }

  function preload() {
    if (preloading || !enabled || !AudioEngine || !window.OfflineAudioContext) return preloading;
    const decoder = new OfflineAudioContext(1, 1, 22050);   // decoding needs no permission to play
    preloading = Promise.all(NAMES.map(async (name) => {
      try {
        const response = await fetch(SOUND_FOLDER + name + ".wav");
        if (response.ok) buffers.set(name, await decoder.decodeAudioData(await response.arrayBuffer()));
      } catch (error) { /* this one sound stays silent */ }
    }));
    return preloading;
  }

  function stopCurrent() {
    if (!current) return;
    try { current.source.stop(); } catch (error) { /* already finished */ }
    current = null;
  }

  function play(name) {
    if (!enabled || busy.size || document.hidden) return;
    const buffer = buffers.get(name);
    if (!buffer || !context || context.state !== "running") return;     // never forced before the browser allows it
    const now = performance.now();
    const rank = CONFIRMATIONS.has(name) ? 2 : 1;
    const playing = current && now < current.endsAt;
    if (now - lastAt < MIN_GAP_MS && (!playing || rank <= current.rank)) return;
    if (playing && rank < current.rank) return;              // a click never cuts off a confirmation
    try {
      stopCurrent();
      const source = context.createBufferSource();
      source.buffer = buffer;
      source.connect(master);
      const entry = { source, rank, endsAt: now + buffer.duration * 1000 };
      source.onended = () => {
        source.disconnect();
        if (current === entry) current = null;
      };
      source.start();
      current = entry;
      lastAt = now;
      api.lastPlayed = name;
    } catch (error) { current = null; }
  }

  /* ---------- Preferences: saved to the account, shown in Settings and by the quick mute ---------- */
  const quick = document.querySelector("[data-sound-toggle]");
  const masterSwitch = document.querySelector("[data-sound-master]");
  const slider = document.querySelector("[data-sound-volume-control]");
  const valueLabel = document.querySelector("[data-sound-output]");
  const previewButton = document.querySelector("[data-sound-preview]");
  const stateLabel = document.querySelector("[data-sound-state]");
  const statusLine = document.querySelector("[data-sound-status]");

  function showState() {
    root.dataset.sound = enabled ? "on" : "off";
    root.dataset.soundVolume = String(volume);
    if (quick) {
      const label = enabled ? "Mute sound effects" : "Unmute sound effects";
      quick.setAttribute("aria-label", label);
      quick.setAttribute("aria-pressed", String(!enabled));
      quick.title = label;
    }
    if (masterSwitch) masterSwitch.checked = enabled;
    if (slider) { slider.value = String(volume); slider.disabled = !enabled; }
    if (valueLabel) valueLabel.textContent = volume + "%";
    if (previewButton) previewButton.disabled = !enabled;
    if (stateLabel) {
      stateLabel.textContent = enabled ? "On" : "Off";
      stateLabel.classList.toggle("is-saved", enabled);
      stateLabel.classList.toggle("is-unsaved", !enabled);
    }
  }

  function send(keepalive) {
    if (!quick || !savePending) return;
    savePending = false;
    const body = new FormData();
    body.append("csrf_token", quick.dataset.csrf);
    body.append("volume", String(volume));
    if (enabled) body.append("enabled", "on");
    fetch(quick.dataset.save, { method: "POST", body, keepalive }).then((response) => {
      if (statusLine) statusLine.textContent = response.ok ? "Saved to your account." : "That could not be saved. Please try again.";
    }).catch(() => {
      if (statusLine) statusLine.textContent = "That could not be saved. Please try again.";
    });
  }

  function saveSoon() {
    savePending = true;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => send(false), SAVE_DELAY_MS);
  }

  function setEnabled(value) {
    enabled = value;
    if (enabled) { preload(); wake(); } else stopCurrent();
    showState();
    saveSoon();
    if (enabled && preloading) preloading.then(() => play("toggle"));
  }

  function setVolume(value) {
    volume = Math.max(0, Math.min(100, value));
    if (master) master.gain.value = gainFor(volume);
    showState();
    saveSoon();
  }

  if (quick) quick.addEventListener("click", () => setEnabled(!enabled));
  if (masterSwitch) masterSwitch.addEventListener("change", () => setEnabled(masterSwitch.checked));
  if (slider) {
    slider.addEventListener("input", () => setVolume(Number(slider.value)));
    slider.addEventListener("change", () => play("success"));
  }
  if (previewButton) previewButton.addEventListener("click", () => play("success"));

  /* ---------- Interface sounds, from one set of listeners for the whole page ---------- */
  const SILENT = "[data-sound-toggle], [data-sound-preview], [data-chat-launcher], [data-chat-close], [data-chat-new], [data-chat-send], [data-chat-suggest], .theme-card";
  const QUIET_CHANGES = "[data-sound-master], .select-cell input, [data-bulk-all]";

  document.addEventListener("pointerdown", wake, true);
  document.addEventListener("keydown", wake, true);

  document.addEventListener("click", (event) => {
    if (!event.isTrusted) return;                             // scripted clicks are not user actions
    const target = event.target.closest("a, button, summary");
    if (!target || target.closest(SILENT)) return;
    if (target.matches(".nav-link, .settings-leaf, .brand")) play("nav");
    else if (target.matches('[role="tab"], [data-settings-parent], [data-settings-menu], summary')) play("tab");
    else if (target.matches("button, .btn")) play("click");
  });
  document.addEventListener("change", (event) => {
    const field = event.target;
    if (!field.matches || field.matches(QUIET_CHANGES)) return;
    if (field.matches('input[type="checkbox"], input[type="radio"]')) play("toggle");
    else if (field.matches("select")) play("close");
  });
  document.addEventListener("mousedown", (event) => {
    if (event.target.matches && event.target.matches("select")) play("open");
  });
  document.addEventListener("invalid", () => play("validate"), true);
  document.addEventListener("close", (event) => {
    if (event.target instanceof HTMLDialogElement) play("close");
  }, true);
  if (window.HTMLDialogElement && HTMLDialogElement.prototype.showModal) {
    const showModal = HTMLDialogElement.prototype.showModal;
    HTMLDialogElement.prototype.showModal = function () {
      showModal.apply(this, arguments);
      play("open");
    };
  }

  /* ---------- Results that arrive on the next page: played only if the server confirmed them ---------- */
  function intentFor(path) {
    if (path.endsWith("/delete-selected")) return "delete-bulk";
    if (path.endsWith("/delete") || path.endsWith("/memory/clear")) return "delete";
    if (path.endsWith("/import")) return "import";
    return "success";
  }
  function remember(value) {
    try { window.sessionStorage.setItem(INTENT_KEY, value); } catch (error) { /* optional */ }
  }
  function takeIntent() {
    try {
      const saved = JSON.parse(window.sessionStorage.getItem(INTENT_KEY));
      window.sessionStorage.removeItem(INTENT_KEY);
      return saved && Date.now() - saved.at < INTENT_LIFETIME_MS ? saved.sound : null;
    } catch (error) { return null; }
  }

  function clearExportCookie() { document.cookie = EXPORT_COOKIE + "=; Max-Age=0; path=/; SameSite=Lax"; }
  function watchForExport() {
    clearExportCookie();
    clearInterval(exportTimer);
    let checks = 0;
    exportTimer = setInterval(() => {
      checks += 1;
      if (document.cookie.includes(EXPORT_COOKIE + "=")) {
        clearInterval(exportTimer);
        clearExportCookie();
        play("export");
      } else if (checks > 240) clearInterval(exportTimer);    // stops looking after a minute
    }, 250);
  }

  document.addEventListener("submit", (event) => {
    if (event.defaultPrevented) return;                       // handled on this page
    const form = event.target;
    if (form.matches("[data-export-form]")) watchForExport();
    else if (form.method === "post") remember(JSON.stringify({ sound: intentFor(new URL(form.action).pathname), at: Date.now() }));
  });

  async function playPageResult() {
    const intent = takeIntent();
    if (!intent || !enabled) return;
    const failed = document.querySelector(".flash.error");
    const invalid = document.querySelector('[aria-invalid="true"], .error-summary');
    const worked = document.querySelector(".flash.success");
    const sound = failed || (invalid && intent !== "success") ? "error" : invalid ? "validate" : worked ? intent : null;
    if (!sound) return;
    await preload();
    wake();                                                   // allowed only if the browser still trusts this visit
    if (context) await Promise.race([context.resume().catch(() => {}), new Promise((done) => setTimeout(done, 250))]);
    play(sound);
  }

  const api = {
    play,
    lastPlayed: null,
    setBusy(reason, active) {
      if (active) { busy.add(reason); stopCurrent(); } else busy.delete(reason);
    },
  };
  window.FinSound = api;

  document.addEventListener("visibilitychange", () => { if (document.hidden) stopCurrent(); });
  window.addEventListener("pagehide", () => {
    clearTimeout(saveTimer);
    send(true);
    clearInterval(exportTimer);
  });

  showState();
  if (enabled) (window.requestIdleCallback || ((work) => setTimeout(work, 300)))(() => preload());
  playPageResult();
})();
