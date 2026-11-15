/* J.L. FinCore - the Light/Dark switch on the sign-in page.
   Runs in the page head so the saved theme is applied before anything is drawn. */
(function () {
  "use strict";

  const KEY = "fincore-login-theme";
  const root = document.documentElement;

  function savedTheme() {
    try { return window.localStorage.getItem(KEY) === "dark" ? "dark" : "light"; } catch (error) { return "light"; }
  }
  function remember(theme) {
    try { window.localStorage.setItem(KEY, theme); } catch (error) { /* the choice lasts for this page only */ }
  }

  root.dataset.loginTheme = savedTheme();

  document.addEventListener("DOMContentLoaded", () => {
    const toggle = document.querySelector("[data-login-theme-toggle]");
    const label = toggle.querySelector("[data-login-theme-label]");

    function describe() {
      const next = root.dataset.loginTheme === "dark" ? "light" : "dark";
      label.textContent = next === "dark" ? "Dark" : "Light";
      toggle.setAttribute("aria-label", `Switch to ${next} theme`);
      toggle.title = `Switch to ${next} theme`;
    }

    toggle.addEventListener("click", () => {
      const theme = root.dataset.loginTheme === "dark" ? "light" : "dark";
      root.dataset.loginTheme = theme;
      remember(theme);
      describe();
    });
    describe();
    toggle.hidden = false;
  });
})();
