"use strict";
// Light or dark: follows the system and browser while set to "auto" (also while running); the menu can overrule it.
// Loaded in the head, so that the page is never painted in the wrong one first.
const THEME = (() => {
  const dark = matchMedia("(prefers-color-scheme: dark)");
  let choice = "auto";
  try { choice = localStorage.getItem("theme") || "auto"; } catch {}
  const apply = () => (document.documentElement.dataset.theme = choice === "auto" ? (dark.matches ? "dark" : "light") : choice);
  dark.addEventListener("change", apply);
  addEventListener("storage", (e) => { if (e.key === "theme") { choice = e.newValue || "auto"; apply(); } });   // other tabs
  apply();
  return {
    get choice() { return choice; },
    set(next) { choice = next; try { localStorage.setItem("theme", next); } catch {} apply(); },
  };
})();
