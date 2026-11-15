/* J.L. FinCore - the Customization page: live themes, accent preview and the image cropper. */
(function () {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const root = document.documentElement;

  /* Colours fade for a moment when the theme changes, instead of jumping. */
  let switchTimer = null;
  function fadeThemeChange() {
    root.classList.add("theme-switching");
    clearTimeout(switchTimer);
    switchTimer = setTimeout(() => root.classList.remove("theme-switching"), 450);
  }

  function setPill(pill, saved, text) {
    pill.classList.toggle("is-saved", saved);
    pill.classList.toggle("is-unsaved", !saved);
    pill.textContent = text;
  }

  /* ---------- Category tabs ---------- */
  const tabs = $$("[data-tab]");
  const TAB_FOR_ADDRESS = { themes: "appearance", motion: "appearance", "display-name": "personalization", logo: "personalization", banner: "personalization" };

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
    const address = window.location.hash.slice(1);
    const name = TAB_FOR_ADDRESS[address] || address;
    if (tabs.some((tab) => tab.dataset.tab === name)) openTab(name, false);
  }
  window.addEventListener("hashchange", openTabFromAddress);
  openTabFromAddress();

  function applyTokens(tokens) {
    Object.entries(tokens).forEach(([name, value]) => root.style.setProperty("--" + name, value));
    root.style.colorScheme = tokens["color-scheme"];
  }

  async function postForm(form, submitter) {
    const response = await fetch(form.action, {
      method: "POST",
      body: new FormData(form, submitter || undefined),
      headers: { "X-Requested-With": "fetch" },
    });
    if (response.redirected) { window.location.href = response.url; return null; } // signed out
    return response.json();
  }

  /* ---------- Accent colour ---------- */
  const accentForm = $("[data-accent-form]");
  const picker = $("#accent-picker");
  const accentInput = $("#accent-input");
  const accentStatus = $("[data-accent-status]");
  const undoButton = $("[data-accent-undo]");
  const accentState = $("[data-accent-state]");
  const accentValue = $("[data-accent-value]");
  let savedTokens = null;
  let previewTimer = null;

  function showAccentStatus(message, isError) {
    accentStatus.textContent = message;
    accentStatus.classList.toggle("is-error", Boolean(isError));
  }

  function endPreview() {
    savedTokens = null;
    undoButton.hidden = true;
    accentValue.textContent = accentForm.dataset.saved;
    setPill(accentState, true, "Saved");
  }

  function rememberPageColours(names) {
    if (savedTokens) return;
    savedTokens = {};
    const page = getComputedStyle(root);
    names.forEach((name) => { savedTokens[name] = page.getPropertyValue("--" + name).trim(); });
  }

  async function previewColour(text) {
    const address = accentForm.dataset.previewUrl + "?theme=" + encodeURIComponent(accentForm.dataset.theme)
      + "&color=" + encodeURIComponent(text);
    try {
      const response = await fetch(address);
      const data = await response.json();
      if (!data.ok) { showAccentStatus(data.message, true); return; }
      rememberPageColours(Object.keys(data.tokens));
      applyTokens(data.tokens);
      picker.value = data.hex;
      accentValue.textContent = data.hex;
      undoButton.hidden = false;
      setPill(accentState, false, "Previewing, not saved");
      showAccentStatus(data.adjusted
        ? "Preview shown. This colour was adjusted slightly so it stays readable. Choose Apply colour to keep it."
        : "Preview shown. Choose Apply colour to keep it.");
    } catch (error) {
      showAccentStatus("The preview could not be loaded. Please try again.", true);
    }
  }

  function schedulePreview(text) {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(() => previewColour(text), 220);
  }

  picker.addEventListener("input", () => { accentInput.value = picker.value; schedulePreview(picker.value); });
  accentInput.addEventListener("input", () => { if (accentInput.value.trim()) schedulePreview(accentInput.value); });
  $$("[data-swatch]").forEach((swatch) => {
    swatch.style.background = swatch.dataset.swatch;
    swatch.addEventListener("click", () => { accentInput.value = swatch.dataset.swatch; previewColour(swatch.dataset.swatch); });
  });
  undoButton.addEventListener("click", () => {
    applyTokens(savedTokens);
    accentInput.value = accentForm.dataset.saved;
    picker.value = accentForm.dataset.saved;
    endPreview();
    showAccentStatus("Preview cancelled.");
    accentInput.focus();
  });

  accentForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearTimeout(previewTimer);
    try {
      const data = await postForm(accentForm, event.submitter);
      if (!data) return;
      showAccentStatus(data.message, !data.ok);
      if (window.FinSound) window.FinSound.play(data.ok ? "success" : "error");
      if (!data.ok) return;
      applyTokens(data.tokens);
      const activeCard = $(`.theme-card[value="${accentForm.dataset.theme}"]`);
      Object.entries(data.tokens).forEach(([name, value]) => activeCard.style.setProperty("--" + name, value));
      const value = data.accent || data.tokens.accent;
      accentForm.dataset.saved = value;
      accentInput.value = value;
      picker.value = value;
      endPreview();
    } catch (error) {
      showAccentStatus("The colour could not be saved. Please try again.", true);
    }
  });

  /* ---------- Themes and animations ---------- */
  function afterThemeChange(data) {
    fadeThemeChange();
    applyTokens(data.tokens);
    if (root.dataset.theme !== data.theme && window.FinSound) window.FinSound.play("theme");
    root.dataset.theme = data.theme;
    root.dataset.effects = data.effects ? "on" : "off";
    const activeCard = $(`.theme-card[value="${data.theme}"]`);
    $("[data-active-theme]").textContent = activeCard.dataset.label;
    $("[data-accent-for]").textContent = data.accent_allowed ? "Accent for the " + activeCard.dataset.label + " theme" : "Set by " + activeCard.dataset.label;
    $$(".theme-card").forEach((card) => card.setAttribute("aria-pressed", String(card.value === data.theme)));
    accentForm.dataset.theme = data.theme;
    $("[data-accent-fieldset]").disabled = !data.accent_allowed;
    $("[data-accent-locked]").hidden = data.accent_allowed;
    const value = data.accent_allowed ? (data.accent || data.tokens.accent) : data.tokens.accent;
    accentForm.dataset.saved = value;
    accentInput.value = value;
    picker.value = value;
    endPreview();
    showAccentStatus("");
  }

  $$("[data-theme-form]").forEach((form) => {
    const status = $("[data-theme-status]", form);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        if (event.submitter) event.submitter.setAttribute("aria-busy", "true");
        const data = await postForm(form, event.submitter);
        if (event.submitter) event.submitter.removeAttribute("aria-busy");
        if (!data) return;
        status.textContent = data.message;
        status.classList.toggle("is-error", !data.ok);
        if (data.ok) afterThemeChange(data);
        else if (window.FinSound) window.FinSound.play("error");
      } catch (error) {
        status.textContent = "The change could not be saved. Please try again.";
        status.classList.add("is-error");
      }
    });
  });
  $$("[data-auto-theme-submit]").forEach((input) =>
    input.addEventListener("change", () => input.form.requestSubmit()));

  $$("[data-use-theme]").forEach((button) => button.addEventListener("click", () => {
    $(`.theme-card[value="${button.dataset.useTheme}"]`).click();
  }));

  const firstActive = $('.theme-card[aria-pressed="true"]');
  $("[data-accent-for]").textContent = accentForm.dataset.theme === "dark" || accentForm.dataset.theme === "light"
    ? "Accent for the " + firstActive.dataset.label + " theme" : "Set by " + firstActive.dataset.label;

  /* ---------- Display name: live preview and unsaved state ---------- */
  const nameInput = $("#display_name");
  const nameState = $("[data-name-state]");
  const nameTarget = $("[data-profile-name]");
  const initialTarget = $("[data-profile-initial]");
  nameInput.addEventListener("input", () => {
    const shown = nameInput.value.trim() || nameTarget.dataset.fallback;
    nameTarget.textContent = shown;
    if (initialTarget) initialTarget.textContent = shown.slice(0, 1);
    const saved = nameInput.value.trim() === nameInput.dataset.saved;
    setPill(nameState, saved, saved ? "Saved" : "Not saved yet");
  });

  /* ---------- Image cropper ---------- */
  const dialog = $("#crop-dialog");
  const canvas = $("#crop-canvas");
  const context = canvas.getContext("2d");
  const previewCanvas = $("#crop-preview");
  const zoomInput = $("#crop-zoom");
  const shapesBox = $("#crop-shapes");
  const cropStatus = $("#crop-status");
  const saveButton = $("#crop-save");
  const MARGIN = 28;
  const MAX_FILE = 8 * 1024 * 1024;
  const TYPES = ["image/jpeg", "image/png", "image/webp", "image/gif"];

  const crop = { image: null, file: null, uploadUrl: "", ratio: 1, shape: "", frame: null, scale: 1, minScale: 1, x: 0, y: 0, trigger: null };

  function layoutFrame() {
    let width = canvas.width - MARGIN * 2;
    let height = width / crop.ratio;
    if (height > canvas.height - MARGIN * 2) {
      height = canvas.height - MARGIN * 2;
      width = height * crop.ratio;
    }
    crop.frame = { x: (canvas.width - width) / 2, y: (canvas.height - height) / 2, width, height };
    crop.minScale = Math.max(width / crop.image.naturalWidth, height / crop.image.naturalHeight);
  }

  function keepFrameCovered() {
    const f = crop.frame;
    const width = crop.image.naturalWidth * crop.scale;
    const height = crop.image.naturalHeight * crop.scale;
    crop.x = Math.min(f.x, Math.max(f.x + f.width - width, crop.x));
    crop.y = Math.min(f.y, Math.max(f.y + f.height - height, crop.y));
  }

  function selection() {
    const f = crop.frame;
    return { x: (f.x - crop.x) / crop.scale, y: (f.y - crop.y) / crop.scale, width: f.width / crop.scale, height: f.height / crop.scale };
  }

  function draw() {
    keepFrameCovered();
    const f = crop.frame;
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.drawImage(crop.image, crop.x, crop.y, crop.image.naturalWidth * crop.scale, crop.image.naturalHeight * crop.scale);
    context.fillStyle = "rgba(0, 0, 0, 0.58)";
    context.fillRect(0, 0, canvas.width, f.y);
    context.fillRect(0, f.y + f.height, canvas.width, canvas.height - f.y - f.height);
    context.fillRect(0, f.y, f.x, f.height);
    context.fillRect(f.x + f.width, f.y, canvas.width - f.x - f.width, f.height);
    context.strokeStyle = "#ffffff";
    context.lineWidth = 2;
    context.strokeRect(f.x, f.y, f.width, f.height);

    const part = selection();
    previewCanvas.height = 80;
    previewCanvas.width = Math.min(180, Math.round(80 * crop.ratio));
    previewCanvas.height = Math.round(previewCanvas.width / crop.ratio);
    previewCanvas.getContext("2d").drawImage(crop.image, part.x, part.y, part.width, part.height, 0, 0, previewCanvas.width, previewCanvas.height);
  }

  function zoomTo(value) {
    const f = crop.frame;
    const centreX = (f.x + f.width / 2 - crop.x) / crop.scale;
    const centreY = (f.y + f.height / 2 - crop.y) / crop.scale;
    crop.scale = crop.minScale * (1 + (value / 100) * 4); // up to 5x
    crop.x = f.x + f.width / 2 - centreX * crop.scale;
    crop.y = f.y + f.height / 2 - centreY * crop.scale;
    draw();
  }

  function setShape(shape, ratio) {
    crop.shape = shape;
    crop.ratio = ratio;
    layoutFrame();
    crop.scale = crop.minScale;
    crop.x = crop.frame.x + (crop.frame.width - crop.image.naturalWidth * crop.scale) / 2;
    crop.y = crop.frame.y + (crop.frame.height - crop.image.naturalHeight * crop.scale) / 2;
    zoomInput.value = 0;
    draw();
  }

  function buildShapeChoices(shapes) {
    shapesBox.textContent = "";
    Object.entries(shapes).forEach(([shape, ratio], position) => {
      const id = "crop-shape-" + position;
      const input = document.createElement("input");
      input.type = "radio"; input.name = "crop-shape"; input.id = id; input.checked = position === 0;
      input.addEventListener("change", () => setShape(shape, ratio));
      const label = document.createElement("label");
      label.htmlFor = id; label.textContent = shape;
      shapesBox.append(input, label);
    });
    const [firstShape, firstRatio] = Object.entries(shapes)[0];
    setShape(firstShape, firstRatio);
  }

  function showInputError(kind, message) {
    $(`[data-crop-error="${kind}"]`).textContent = message;
  }

  $$("[data-crop-input]").forEach((input) => {
    input.addEventListener("change", () => {
      const file = input.files[0];
      const kind = input.dataset.kind;
      showInputError(kind, "");
      if (!file) return;
      if (!TYPES.includes(file.type)) { showInputError(kind, "Please choose a JPG, PNG, WEBP or GIF image."); input.value = ""; return; }
      if (file.size > MAX_FILE) { showInputError(kind, "Please choose an image under 8 MB."); input.value = ""; return; }

      const reader = new FileReader();
      reader.onload = () => {
        const image = new Image();
        image.onload = () => {
          crop.image = image;
          crop.file = file;
          crop.uploadUrl = input.dataset.uploadUrl;
          crop.trigger = input;
          $("#crop-title").textContent = "Crop your " + input.dataset.title.toLowerCase();
          cropStatus.textContent = "";
          dialog.showModal();
          buildShapeChoices(JSON.parse(input.dataset.shapes));
          canvas.focus();
        };
        image.onerror = () => showInputError(kind, "That image could not be opened. Please try another file.");
        image.src = reader.result;
      };
      reader.onerror = () => showInputError(kind, "That image could not be opened. Please try another file.");
      reader.readAsDataURL(file);
      input.value = ""; // so the same file can be chosen again
    });
  });

  dialog.addEventListener("close", () => { if (crop.trigger) crop.trigger.focus(); });

  /* Dragging with a mouse or finger */
  let drag = null;
  function canvasScale() { return canvas.width / canvas.getBoundingClientRect().width; }
  canvas.addEventListener("pointerdown", (event) => {
    drag = { x: event.clientX, y: event.clientY };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!drag) return;
    const ratio = canvasScale();
    crop.x += (event.clientX - drag.x) * ratio;
    crop.y += (event.clientY - drag.y) * ratio;
    drag = { x: event.clientX, y: event.clientY };
    draw();
  });
  canvas.addEventListener("pointerup", () => { drag = null; });
  canvas.addEventListener("pointercancel", () => { drag = null; });

  canvas.addEventListener("wheel", (event) => {
    event.preventDefault();
    const value = Math.min(100, Math.max(0, Number(zoomInput.value) + (event.deltaY < 0 ? 4 : -4)));
    zoomInput.value = value;
    zoomTo(value);
  }, { passive: false });
  zoomInput.addEventListener("input", () => zoomTo(Number(zoomInput.value)));

  function move(dx, dy) {
    crop.x += dx * 12;
    crop.y += dy * 12;
    draw();
  }
  $$("[data-crop-move]").forEach((button) => {
    const [dx, dy] = button.dataset.cropMove.split(",").map(Number);
    button.addEventListener("click", () => move(dx, dy));
  });
  canvas.addEventListener("keydown", (event) => {
    const moves = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (moves[event.key]) { event.preventDefault(); move(...moves[event.key]); }
    if (event.key === "+" || event.key === "=" || event.key === "-") {
      event.preventDefault();
      const value = Math.min(100, Math.max(0, Number(zoomInput.value) + (event.key === "-" ? -5 : 5)));
      zoomInput.value = value;
      zoomTo(value);
    }
  });

  saveButton.addEventListener("click", async () => {
    const part = selection();
    const body = new FormData();
    body.append("csrf_token", $("#crop-csrf").value);
    body.append("image", crop.file);
    body.append("shape", crop.shape);
    body.append("x", Math.round(part.x));
    body.append("y", Math.round(part.y));
    body.append("width", Math.round(part.width));
    saveButton.classList.add("is-loading");
    saveButton.disabled = true;
    cropStatus.textContent = "";
    try {
      const response = await fetch(crop.uploadUrl, { method: "POST", body, headers: { "X-Requested-With": "fetch" } });
      const data = await response.json();
      if (data.ok) { window.location.reload(); return; }
      cropStatus.textContent = data.message;
    } catch (error) {
      cropStatus.textContent = "The image could not be saved. It may be too large. Please try again.";
    }
    saveButton.classList.remove("is-loading");
    saveButton.disabled = false;
  });
})();
