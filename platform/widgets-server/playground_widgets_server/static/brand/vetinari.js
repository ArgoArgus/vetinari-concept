// Vetinari's theme, the same on every Vetinari page: dark (as M360) unless the viewer chose light. Sets .dark
// or .light on <html>, which the pages' Tailwind dark variant and every <pg-widget theme="auto"> follow. Load it in
// <head> (no defer) so the page never flashes the other theme. A button with [data-vt-theme] toggles it.
(() => {
  const KEY = "vetinari-theme";
  const read = () => { try { return localStorage.getItem(KEY); } catch (e) { return null; } };
  const write = (v) => { try { localStorage.setItem(KEY, v); } catch (e) { /* private mode */ } };
  const apply = (t) => {
    const root = document.documentElement;
    root.classList.toggle("dark", t === "dark");
    root.classList.toggle("light", t !== "dark");
    document.querySelectorAll("[data-vt-theme]").forEach((b) => {
      b.setAttribute("aria-label", t === "dark" ? "Switch to light" : "Switch to dark");
      b.textContent = t === "dark" ? "☀" : "☾";
    });
  };
  const current = () => (read() === "light" ? "light" : "dark");
  apply(current());
  window.vetinariTheme = {
    get: current,
    set: (t) => { write(t); apply(t); },
    toggle: () => window.vetinariTheme.set(current() === "dark" ? "light" : "dark"),
  };
  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-vt-theme]")) window.vetinariTheme.toggle();
  });
  document.addEventListener("DOMContentLoaded", () => apply(current()));
})();
