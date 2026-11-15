/* J.L. FinCore - the Settings tree. It opens the existing tabs and shows one subsection at a time;
   saving is still done by customization.js and chatbot-settings.js.
   Loaded without "defer" so the address is read before those scripts rewrite it. */
(function () {
  "use strict";

  const requested = window.location.hash.slice(1);
  const STORE_KEY = "fincore-settings-leaf";
  const OLD_ADDRESSES = {
    appearance: "normal-themes", themes: "normal-themes", motion: "theme-animations", accent: "accent-colours",
    personalization: "display-name", identity: "chatbot-identity", personality: "personality-presets",
    voice: "voice-settings", memory: "saved-memories", privacy: "privacy-information",
  };

  function lastLeaf() {
    try { return window.sessionStorage.getItem(STORE_KEY); } catch (error) { return null; }
  }
  function rememberLeaf(name) {
    try { window.sessionStorage.setItem(STORE_KEY, name); } catch (error) { /* only a convenience */ }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const tree = document.querySelector("[data-settings-tree]");
    const leaves = Array.from(tree.querySelectorAll("[data-leaf]"));
    const pageLeaves = leaves.filter((leaf) => leaf.dataset.page === tree.dataset.page);
    const menu = tree.querySelector("[data-settings-menu]");
    const currentLabel = tree.querySelector("[data-settings-current]");
    const findLeaf = (name) => pageLeaves.find((leaf) => leaf.dataset.leaf === name);

    function setGroupOpen(group, open) {
      group.querySelector("[data-settings-parent]").setAttribute("aria-expanded", String(open));
      group.querySelector(".settings-leaves").hidden = !open;
    }

    function setMenuOpen(open) {
      tree.classList.toggle("is-open", open);
      menu.setAttribute("aria-expanded", String(open));
    }

    function select(leaf) {
      const name = leaf.dataset.leaf;
      document.getElementById("tab-" + leaf.dataset.panel).click();      // the existing tab opens the panel
      document.querySelectorAll("[data-section]").forEach((section) => {
        section.classList.toggle("is-section-hidden", !section.dataset.section.split(" ").includes(name));
      });
      const heading = document.querySelector("#panel-" + leaf.dataset.panel + " .studio-heading");
      heading.querySelector("h2").textContent = leaf.textContent;
      heading.querySelector("p").textContent = leaf.dataset.description;

      leaves.forEach((item) => (item === leaf ? item.setAttribute("aria-current", "page") : item.removeAttribute("aria-current")));
      setGroupOpen(leaf.closest("[data-settings-group]"), true);
      currentLabel.textContent = leaf.textContent;
      rememberLeaf(name);
      window.history.replaceState(null, "", "#" + name);
      setMenuOpen(false);
    }

    function leafForAddress(address) {
      if (findLeaf(address)) return findLeaf(address);
      const mapped = findLeaf(OLD_ADDRESSES[address]);
      const previous = findLeaf(lastLeaf());
      if (mapped && previous && previous.dataset.panel === mapped.dataset.panel) return previous;   // returning from a save
      return mapped || pageLeaves[0];
    }

    tree.querySelectorAll("[data-settings-parent]").forEach((parent) => {
      parent.addEventListener("click", () => {
        setGroupOpen(parent.closest("[data-settings-group]"), parent.getAttribute("aria-expanded") !== "true");
      });
    });
    pageLeaves.forEach((leaf) => leaf.addEventListener("click", (event) => {
      event.preventDefault();
      select(leaf);
      window.scrollTo(0, 0);
    }));
    menu.addEventListener("click", () => setMenuOpen(!tree.classList.contains("is-open")));
    window.addEventListener("hashchange", (event) => select(leafForAddress(new URL(event.newURL).hash.slice(1))));

    select(leafForAddress(requested));
  });
})();
