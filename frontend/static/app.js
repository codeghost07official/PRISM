/* J.L. FinCore - small interface behaviours: dialogs, shortcuts, loading states and
   fetching the dashboard's analytics section. */
(function () {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  /* ---------- Mobile sidebar ---------- */
  const openButton = $("[data-open-sidebar]");
  const backdrop = $("[data-close-sidebar]");
  function setSidebar(open) {
    document.body.classList.toggle("sidebar-open", open);
    if (backdrop) backdrop.hidden = !open;
    if (openButton) openButton.setAttribute("aria-expanded", String(open));
    if (open) { const first = $("#sidebar a"); if (first) first.focus(); }
  }
  if (openButton) openButton.addEventListener("click", () => setSidebar(true));
  if (backdrop) backdrop.addEventListener("click", () => setSidebar(false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.body.classList.contains("sidebar-open")) {
      setSidebar(false);
      if (openButton) openButton.focus();
    }
  });

  /* ---------- Welcome marquee: pausing it is remembered in this browser ---------- */
  const marquee = $("[data-marquee]");
  if (marquee) {
    const toggle = $("[data-marquee-toggle]", marquee);
    const setPaused = (paused) => {
      marquee.classList.toggle("is-paused", paused);
      toggle.setAttribute("aria-pressed", String(paused));
      toggle.setAttribute("aria-label", paused ? "Play welcome message" : "Pause welcome message");
      $("path", toggle).setAttribute("d", paused ? "M7 4.5v15l12-7.5-12-7.5Z" : "M9 5v14M15 5v14");
    };
    let stored = null;
    try { stored = window.localStorage.getItem("marquee-paused"); } catch (error) { /* storage is optional */ }
    setPaused(stored === "true");
    toggle.addEventListener("click", () => {
      const paused = !marquee.classList.contains("is-paused");
      setPaused(paused);
      try { window.localStorage.setItem("marquee-paused", String(paused)); } catch (error) { /* storage is optional */ }
    });
  }

  /* ---------- Flash messages ---------- */
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-dismiss-flash]");
    if (button) button.closest(".flash").remove();
  });

  /* ---------- Show / hide password ---------- */
  $$("[data-toggle-password]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.togglePassword);
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      const label = show ? "Hide password" : "Show password";
      button.setAttribute("aria-label", label);
      button.title = label;
    });
  });

  /* ---------- Confirm-password check ---------- */
  $$("[data-match]").forEach((confirm) => {
    const original = document.getElementById(confirm.dataset.match);
    const check = () => confirm.setCustomValidity(
      confirm.value && confirm.value !== original.value ? "Passwords do not match." : "");
    confirm.addEventListener("input", check);
    original.addEventListener("input", check);
  });

  /* ---------- CAPTCHA refresh ---------- */
  const captchaButton = $("[data-refresh-captcha]");
  if (captchaButton) {
    captchaButton.addEventListener("click", async () => {
      captchaButton.disabled = true;
      try {
        const response = await fetch(captchaButton.dataset.refreshCaptcha, {
          headers: { Accept: "application/json" }, credentials: "same-origin",
        });
        if (!response.ok) throw new Error("Request failed");
        const data = await response.json();
        $("#captcha-question").textContent = data.question + " = ?";
        const answer = $("#captcha_answer");
        answer.value = "";
        answer.focus();
      } catch (error) {
        window.location.reload();
      } finally {
        captchaButton.disabled = false;
      }
    });
  }

  /* ---------- Loading state on submit (also prevents double submits) ---------- */
  $$("form[data-loading-form]").forEach((form) => {
    form.addEventListener("submit", () => {
      const button = form.querySelector('button[type="submit"]');
      if (button) {
        button.classList.add("is-loading");
        button.setAttribute("aria-busy", "true");
        // Disable after the browser has collected the form data.
        setTimeout(() => { button.disabled = true; }, 0);
      }
    });
  });

  /* ---------- Income / expense toggle updates the submit label ---------- */
  function updateTypeLabel(form) {
    const checked = form.querySelector("[data-type-radio]:checked");
    const label = form.querySelector("[data-type-submit] span");
    if (checked && label) label.textContent = "Add " + checked.value;
  }
  $$("form[data-type-form]").forEach((form) => {
    form.addEventListener("change", (event) => {
      if (event.target.matches("[data-type-radio]")) updateTypeLabel(form);
    });
    form.addEventListener("reset", () => setTimeout(() => {
      updateTypeLabel(form);
      $$("[data-counter]", form).forEach(updateCounter);
    }, 0));
  });

  /* ---------- Description character counter ---------- */
  function updateCounter(textarea) {
    const output = document.getElementById(textarea.dataset.counter);
    if (output) output.textContent = textarea.value.length + " / " + textarea.maxLength;
  }
  $$("[data-counter]").forEach((textarea) => {
    updateCounter(textarea);
    textarea.addEventListener("input", () => updateCounter(textarea));
  });

  /* ---------- Dialogs ---------- */
  let lastTrigger = null;
  $$("dialog").forEach((dialog) => {
    $$("[data-close-dialog]", dialog).forEach((button) =>
      button.addEventListener("click", () => dialog.close()));
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close(); // click on the backdrop
    });
    dialog.addEventListener("close", () => {
      if (lastTrigger) lastTrigger.focus();
    });
  });

  const editDialog = $("#edit-dialog");
  if (editDialog) {
    const form = $("[data-edit-form]", editDialog);
    $$("[data-edit]").forEach((button) => {
      button.addEventListener("click", () => {
        const data = button.dataset;
        lastTrigger = button;
        form.action = data.url;
        form.reset();
        $$(".field-error", form).forEach((el) => el.remove());
        $$("[aria-invalid]", form).forEach((el) => el.removeAttribute("aria-invalid"));
        $("#edit-type-" + data.type, form).checked = true;
        $("#edit-name", form).value = data.name;
        $("#edit-amount", form).value = data.amount;
        $("#edit-date", form).value = data.date;
        $("#edit-time", form).value = data.time;
        $("#edit-description", form).value = data.description;
        updateCounter($("#edit-description", form));
        editDialog.showModal();
        $("#edit-name", form).focus();
      });
    });
    if (editDialog.hasAttribute("data-open-on-load")) editDialog.showModal();
    $$(".error-summary a", editDialog).forEach((link) => link.addEventListener("click", (event) => {
      event.preventDefault();
      $(link.getAttribute("href"), editDialog).focus();
    }));
  }

  const deleteDialog = $("#delete-dialog");
  if (deleteDialog) {
    const form = $("[data-delete-form]", deleteDialog);
    $$("[data-delete]").forEach((button) => {
      button.addEventListener("click", () => {
        lastTrigger = button;
        form.action = button.dataset.url;
        $("[data-delete-summary]", deleteDialog).textContent = button.dataset.summary;
        deleteDialog.showModal();
      });
    });
  }

  /* ---------- Selecting several transactions ---------- */
  const bulkBar = $("[data-bulk-bar]");
  if (bulkBar) {
    bulkBar.hidden = false;
    const rows = $$("[data-bulk-row]");
    const selectAll = $("[data-bulk-all]", bulkBar);
    const countLabel = $("[data-bulk-count]", bulkBar);
    const clearButton = $("[data-bulk-clear]", bulkBar);
    const deleteButton = $("[data-bulk-delete]", bulkBar);
    const bulkDialog = $("#bulk-dialog");
    const describe = (count) => count + " transaction" + (count === 1 ? "" : "s");

    function updateSelection() {
      const count = rows.filter((row) => row.checked).length;
      rows.forEach((row) => row.closest("tr").classList.toggle("is-selected", row.checked));
      selectAll.checked = count === rows.length;
      selectAll.indeterminate = count > 0 && count < rows.length;
      countLabel.textContent = count ? describe(count) + " selected" : "None selected";
      clearButton.disabled = count === 0;
      deleteButton.disabled = count === 0;
      $("[data-bulk-delete-label]", bulkBar).textContent = count ? "Delete " + count + " selected" : "Delete selected";
    }

    rows.forEach((row) => row.addEventListener("change", updateSelection));
    selectAll.addEventListener("change", () => {
      rows.forEach((row) => { row.checked = selectAll.checked; });
      updateSelection();
    });
    clearButton.addEventListener("click", () => {
      rows.forEach((row) => { row.checked = false; });
      updateSelection();
      selectAll.focus();
    });
    deleteButton.addEventListener("click", () => {
      const count = rows.filter((row) => row.checked).length;
      lastTrigger = deleteButton;
      $("[data-bulk-title]", bulkDialog).textContent = "Delete " + describe(count) + "?";
      $("[data-bulk-summary]", bulkDialog).textContent = describe(count);
      $("[data-bulk-confirm]", bulkDialog).textContent = "Delete " + describe(count);
      bulkDialog.showModal();
    });
    // Browsers can restore ticks after Back or Reload, so start from what is really ticked.
    window.addEventListener("pageshow", updateSelection);
    updateSelection();
  }

  /* ---------- Auto-submit filters ---------- */
  $$("select[data-auto-submit]").forEach((select) =>
    select.addEventListener("change", () => select.form.requestSubmit()));

  /* ---------- Dashboard analytics: loaded separately, so the page appears first ---------- */
  const analytics = $("[data-analytics-src]");
  if (analytics) {
    const body = $("[data-analytics-body]", analytics);
    const errorBox = $("[data-analytics-error]", analytics);
    const liveStatus = $("[data-analytics-status]", analytics);
    let lastSearch = window.location.search;

    async function loadAnalytics(search, addToHistory) {
      lastSearch = search;
      analytics.classList.add("is-loading");
      errorBox.hidden = true;
      try {
        const response = await fetch(analytics.dataset.analyticsSrc + search);
        if (response.redirected) { window.location.href = response.url; return; } // signed out
        if (!response.ok) throw new Error("Request failed");
        const html = await response.text();
        if (search !== lastSearch) return; // a newer choice was made meanwhile
        body.innerHTML = html;
        liveStatus.textContent = $("#analytics-title", body).textContent + " loaded.";
        if (addToHistory) {
          window.history.pushState(null, "", window.location.pathname + search);
          $("#analytics-title", body).focus({ preventScroll: true }); // keep keyboard users in place
        }
      } catch (error) {
        body.innerHTML = "";
        errorBox.hidden = false;
        liveStatus.textContent = "The charts could not be loaded.";
      }
      analytics.classList.remove("is-loading");
    }

    analytics.addEventListener("change", (event) => {
      const form = event.target.closest("[data-period-form]");
      if (!form) return;
      if (event.target.name === "period") {
        $$("[data-period-input]", form).forEach((input) => {
          const active = input.dataset.periodInput === event.target.value;
          input.hidden = !active;
          input.disabled = !active;
        });
      }
      if (event.target.value) form.requestSubmit();
    });
    analytics.addEventListener("submit", (event) => {
      event.preventDefault();
      const search = "?" + new URLSearchParams(new FormData(event.target)).toString();
      loadAnalytics(search, true);
    });
    analytics.addEventListener("click", (event) => {
      const link = event.target.closest("[data-period-link]");
      if (link && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
        event.preventDefault();
        loadAnalytics(new URL(link.href).search, true);
      }
    });
    $("[data-analytics-retry]", analytics).addEventListener("click", () => loadAnalytics(lastSearch, false));
    window.addEventListener("popstate", () => loadAnalytics(window.location.search, false));
    loadAnalytics(lastSearch, false);
  }

  /* ---------- Move to the import problems so they are seen and announced ---------- */
  const importErrors = $("#import-errors");
  if (importErrors) importErrors.focus();

  /* ---------- Export quick ranges and date check ---------- */
  const exportForm = $("[data-export-form]");
  if (exportForm) {
    const start = $("#start", exportForm);
    const end = $("#end", exportForm);
    const iso = (d) => {
      const local = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
      return local.toISOString().slice(0, 10);
    };
    const check = () => end.setCustomValidity(
      start.value && end.value && start.value > end.value ? "The end date must be on or after the start date." : "");
    start.addEventListener("input", check);
    end.addEventListener("input", check);

    $$("[data-range]", exportForm).forEach((button) => {
      button.addEventListener("click", () => {
        const now = new Date();
        const y = now.getFullYear();
        const m = now.getMonth();
        const range = button.dataset.range;
        if (range === "this-month") { start.value = iso(new Date(y, m, 1)); end.value = iso(now); }
        if (range === "last-month") { start.value = iso(new Date(y, m - 1, 1)); end.value = iso(new Date(y, m, 0)); }
        if (range === "this-year") { start.value = iso(new Date(y, 0, 1)); end.value = iso(now); }
        if (range === "all") { start.value = button.dataset.first; end.value = button.dataset.last; }
        check();
      });
    });
  }
})();
