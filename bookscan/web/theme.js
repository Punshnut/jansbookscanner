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

// The look of the surfaces: "cozy" (paper) or "clean" (plain; in light, white without the warm tint). Light or dark is chosen apart.
const SKIN = (() => {
  let v = "cozy";
  try { v = localStorage.getItem("skin") || v; } catch {}
  const apply = () => (document.documentElement.dataset.skin = v);
  addEventListener("storage", (e) => { if (e.key === "skin") { v = e.newValue || "cozy"; apply(); } });
  apply();
  return { get choice() { return v; }, set(next) { v = next; try { localStorage.setItem("skin", next); } catch {} apply(); } };
})();

// Progress marks on the thumbnails: "together" (the filling disc sits inside the turning ring) or "apart" (disc in the corner).
const RINGS = (() => {
  let v = "together";
  try { v = localStorage.getItem("rings") || v; } catch {}
  const apply = () => (document.documentElement.dataset.rings = v);
  apply();
  return { get choice() { return v; }, set(next) { v = next; try { localStorage.setItem("rings", next); } catch {} apply(); } };
})();

// The font of the interface: "system" (default, the fonts of the computer) or one of the bundled free fonts ("inter", "source") for the same look on every computer.
const FONT = (() => {
  let v = "system";
  try { v = localStorage.getItem("uifont") || "system"; } catch {}
  const apply = () => { if (v === "system") delete document.documentElement.dataset.font; else document.documentElement.dataset.font = v; };
  addEventListener("storage", (e) => { if (e.key === "uifont") { v = e.newValue || "system"; apply(); } });
  apply();
  return {
    get choice() { return v; },
    set(next) { v = next; try { localStorage.setItem("uifont", next); } catch {} apply(); },
  };
})();
