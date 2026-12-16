/** Light or dark: what the page says (or, in a notebook's iframe, the notebook), else the OS setting. */

// What a page says its theme is ("dark", "light" or null), from the markers sites and tools put on <html> or
// <body>: class dark / light (Tailwind, marimo's body), data-theme (marimo, many sites), and JupyterLab's
// data-jp-theme-light. A page that only adds and removes "dark" says nothing when light (see theme="class").
export const THEME_ATTRS = ["class", "data-theme", "data-jp-theme-light"];

export function pageTheme(doc: Document): "dark" | "light" | null {
  for (const node of [doc.documentElement, doc.body]) {
    if (!node) continue;
    const t = (node.dataset.theme || "").toLowerCase();
    if (node.classList.contains("dark") || t === "dark") return "dark";
    if (node.classList.contains("light") || t === "light") return "light";
    if (node.dataset.jpThemeLight === "true") return "light";
    if (node.dataset.jpThemeLight === "false") return "dark";
  }
  return null;
}

/** The pages whose theme a widget follows: its own and, in a same-origin iframe (a notebook's output), the
 *  page around it. */
export function themeDocs(): Document[] {
  const docs = [document];
  try { if (window.parent !== window && window.parent.document) docs.push(window.parent.document); } catch { /* another origin */ }
  return docs;
}

/** Dark for an element by its theme attribute: dark | light | class (Tailwind's <html class="dark">) | auto. */
export function isDark(host: Element): boolean {
  const mode = (host.getAttribute("theme") || "auto").toLowerCase();
  if (mode === "dark") return true;
  if (mode === "light") return false;
  if (mode === "class") {
    const html = document.documentElement;
    return html.classList.contains("dark") || html.dataset.theme === "dark";
  }
  for (const doc of themeDocs()) {
    const t = pageTheme(doc);
    if (t) return t === "dark";
  }
  return matchMedia("(prefers-color-scheme: dark)").matches;
}

/** The series colours: --pg-palette on the element or an ancestor, else M360's. */
export function palette(host: Element): string[] {
  const v = getComputedStyle(host).getPropertyValue("--pg-palette").trim();
  return v ? v.split(",").map((s) => s.trim()).filter(Boolean)
           : ["#007BC2", "#03DAC5", "#1EAFFB", "#F59E0B", "#8B5CF6", "#EF4444", "#10B981", "#002347"];
}
