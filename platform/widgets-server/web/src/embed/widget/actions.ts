/** A widget's own buttons, opt-in with actions="view save" (either or both):
 *    view  the widget larger, in a modal over the page (Esc, the close button or a click outside closes it)
 *    save  the widget as a PNG, drawn in the browser as it shows now (selections, the map's view)
 *  In the header when the widget has one; else in a corner, shown on hover (always on a touch screen). */

import type {PgWidget} from "./element";
import {el} from "../dom";

export type Action = "view" | "save";

/** The actions an element asks for (actions="view save"; a bare `actions` is both). */
export function actionsOf(w: HTMLElement): Action[] {
  const raw = w.getAttribute("actions");
  if (raw === null) return [];
  const asked = raw.trim() ? raw.toLowerCase().split(/[\s,]+/) : ["view", "save"];
  return (["view", "save"] as const).filter((a) => asked.includes(a));
}

const svg = (paths: string) => {
  const t = document.createElement("template");
  t.innerHTML = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" ` +
    `stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;
  return t.content.firstChild as SVGElement;
};
const ICONS = {
  view: '<path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/>',
  save: '<path d="M12 4v11m0 0-4-4m4 4 4-4M5 20h14"/>',
  close: '<path d="M6 6l12 12M18 6 6 18"/>',
};

/** The buttons, or null when none are asked for. `floating`: the widget has no header to put them in. */
export function tools(w: PgWidget, floating: boolean): HTMLElement | null {
  const asked = actionsOf(w);
  if (!asked.length) return null;
  const box = el("div", {class: `tools${floating ? " float" : ""}`, part: "tools"});
  // A map's own buttons in the top right: the floating ones go below them.
  const corner = w.getAttribute("map-controls");
  if (floating && (w.layout?.blocks || []).some((b) => b.type === "map") && (!corner || corner === "top-right"))
    box.classList.add("below-map-controls");
  if (asked.includes("view"))
    box.append(button("view", "View larger", () => openView(w)));
  if (asked.includes("save")) {
    const b = button("save", "Save as PNG", async () => {
      b.disabled = true; b.classList.add("busy");
      try { await savePng(w); } catch (e) { console.warn("pg-widget: couldn't save it as a PNG", e); }
      finally { b.disabled = false; b.classList.remove("busy"); }
    });
    box.append(b);
  }
  return box;
}

function button(icon: keyof typeof ICONS, label: string, onclick: () => void): HTMLButtonElement {
  const b = el("button", {type: "button", class: "tool", title: label, "aria-label": label, onclick: (e: Event) => {
    e.stopPropagation(); onclick();
  }});
  b.append(svg(ICONS[icon]));
  return b;
}

// --- View: the same render, larger, in a modal ----------------------------------------------------------

/** Attributes the larger copy takes from the widget (how it is drawn and where it gets data); not its layout
 *  in the page (fill, frameless, stretch, header="none") nor what drives it (follow). */
const KEEP = ["name", "theme", "embed-key", "api", "ref", "map-controls"];

export function openView(w: PgWidget): void {
  if (!w.layout) return;
  const title = w.getAttribute("header") && w.getAttribute("header") !== "none" ? w.getAttribute("header")! : w.layout.title;
  const big = document.createElement("pg-widget");
  for (const a of KEEP) { const v = w.getAttribute(a); if (v !== null) big.setAttribute(a, v); }
  // What is on screen now, without asking the server again.
  big.setAttribute("data-layout", JSON.stringify(w.layout));
  // Frameless and headless: the modal's own bar carries the title and the buttons.
  big.setAttribute("frameless", "");
  big.setAttribute("header", "none");
  const map = (w.layout.blocks || []).some((b) => b.type === "map");
  if (map) big.setAttribute("fill", "");
  const buttons = el("div", {class: "tools"});
  if (actionsOf(w).includes("save")) {
    const save = button("save", "Save as PNG", async () => {
      save.disabled = true; save.classList.add("busy");
      try { await savePng(big as PgWidget); } catch (e) { console.warn("pg-widget: couldn't save it as a PNG", e); }
      finally { save.disabled = false; save.classList.remove("busy"); }
    });
    buttons.append(save);
  }
  buttons.append(button("close", "Close", () => dlg.close()));
  const dlg = el("dialog", {class: `view${map ? " tall" : ""}`, "aria-label": title || "Widget"},
    el("div", {class: "view-head"}, el("h2", {text: title || "", tabindex: "-1", autofocus: ""}), buttons),
    el("div", {class: "view-body"}, big)) as HTMLDialogElement;
  // The copy is to look at: its clicks don't drive the page (a dashboard's other widgets), nor do its events.
  for (const kind of ["select", "loaded", "error", "follow"])
    dlg.addEventListener(`pg-widget:${kind}`, (e) => { if (e.target !== w) e.stopPropagation(); });
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });   // the backdrop
  dlg.addEventListener("close", () => dlg.remove());
  // In the widget's own shadow root: the modal is in the top layer (over everything, whatever the page's
  // overflow or transforms), and keeps the --pg-* look the page gives the widget.
  w.root.append(dlg);
  dlg.showModal();
  w.emit("view", {name: w.getAttribute("name")});
}

// --- Save: the widget as a PNG, drawn in the browser ----------------------------------------------------

/** The widget as it shows now, as a PNG (2x for sharp text), saved as <name>.png. */
export async function savePng(w: PgWidget, scale = 2): Promise<void> {
  const blob = await png(w, scale);
  const a = el("a", {href: URL.createObjectURL(blob), download: `${w.getAttribute("name") || "widget"}.png`});
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  w.emit("save", {name: w.getAttribute("name"), bytes: blob.size});
}

/** The widget as a PNG (snapshot()). */
export async function png(w: PgWidget, scale = 2): Promise<Blob> {
  const out = await snapshot(w, scale);
  return new Promise((ok, fail) => out.toBlob((b) => (b ? ok(b) : fail(new Error("the PNG couldn't be made"))), "image/png"));
}

/** The widget drawn into a canvas (`scale` pixels a CSS pixel), on its solid surface, for png() and a
 *  dashboard's PDF: its DOM copied into an SVG <foreignObject> with its stylesheets, its theme's resolved colours
 *  and its canvases (charts; maps through their own capture, since a WebGL canvas reads back blank) as images.
 *  Pictures from elsewhere come in as data, or are left out if their server doesn't allow it. */
export async function snapshot(w: PgWidget, scale = 2): Promise<HTMLCanvasElement> {
  const src = w.root;
  const {width, height} = src.getBoundingClientRect();
  const W = Math.ceil(width), H = Math.ceil(height);
  const shots = new Map<HTMLCanvasElement, string>();
  for (const i of w.instances) for (const [c, url] of (await i.snapshot?.()) || []) shots.set(c, url);

  const copy = src.cloneNode(true) as HTMLElement;
  // What scrolled (a table, a card taller than its cell): an SVG image can't scroll, so the copy's content moves.
  const all = [...src.querySelectorAll<HTMLElement>("*")], copyAll = [...copy.querySelectorAll<HTMLElement>("*")];
  all.forEach((n, i) => {
    const c = copyAll[i];
    if (!c) return;
    // what form controls show (a layer's tickbox, a field) is state, not an attribute: write it on the copy
    if (n instanceof HTMLInputElement) {
      if (n.checked) c.setAttribute("checked", ""); else c.removeAttribute("checked");
      c.setAttribute("value", n.value);
    } else if (n instanceof HTMLSelectElement) {
      [...(c as HTMLSelectElement).options].forEach((o, k) => { if (k === n.selectedIndex) o.setAttribute("selected", ""); else o.removeAttribute("selected"); });
    }
    if (!(n.scrollTop || n.scrollLeft)) return;
    c.style.overflow = "hidden";
    for (const k of c.children) (k as HTMLElement).style.transform = `translate(${-n.scrollLeft}px, ${-n.scrollTop}px)`;
  });
  copy.querySelectorAll(".tools, dialog").forEach((n) => n.remove());
  // canvases -> images of what they show
  const canvases = [...src.querySelectorAll("canvas")], copies = [...copy.querySelectorAll("canvas")];
  canvases.forEach((c, i) => {
    let url = shots.get(c);
    if (!url) { try { url = c.toDataURL("image/png"); } catch { url = ""; } }
    const img = el("img", {class: c.getAttribute("class"), style: c.getAttribute("style"), alt: ""});
    img.style.width = `${c.clientWidth}px`; img.style.height = `${c.clientHeight}px`;
    if (url) img.src = url;
    copies[i]?.replaceWith(img);
  });
  // pictures -> data URLs (an SVG drawn as an image loads nothing itself)
  await Promise.all([...copy.querySelectorAll("img")].map(async (img) => {
    const url = img.getAttribute("src") || "";
    if (!url || url.startsWith("data:")) return;
    try { img.src = await dataUrl(new URL(url, location.href).href); } catch { img.removeAttribute("src"); }
  }));
  // The stylesheets, with :host rules on a wrapper that carries the widget's attributes (frameless, fill...).
  // (adopted sheets, and <style> elements a block put in the shadow root, like the map's key)
  const own = [...(w.shadowRoot?.children || [])].filter((n) => n.tagName === "STYLE").map((s) => s.textContent || "");
  const css = [...[...(w.shadowRoot?.adoptedStyleSheets || [])].map((s) => [...s.cssRules].map((r) => r.cssText).join("\n")), ...own]
    .join("\n").replace(/:host\(((?:[^()]|\([^()]*\))*)\)/g, ".pg-host$1").replace(/:host\b/g, ".pg-host");
  // The theme's colours, font and sizes as the page resolves them (the --pg-* the page sets aren't in the copy).
  const live = getComputedStyle(src);
  const vars = [...new Set(css.match(/--_[a-z0-9-]+/g) || [])]
    .map((v) => `${v}:${live.getPropertyValue(v).trim()}`).filter((d) => !d.endsWith(":")).join(";");
  const host = el("div", {class: "pg-host"});
  for (const a of w.attributes) if (!["class", "style", "id"].includes(a.name)) host.setAttribute(a.name, a.value);
  host.setAttribute("style", `width:${W}px;height:${H}px;`);
  copy.setAttribute("style", `${vars};background:${live.getPropertyValue("--_popover").trim() || "#fff"};` +
    `width:${W}px;min-height:${H}px;`);
  host.append(el("style", {text: css}), copy);

  const xml = new XMLSerializer().serializeToString(host);
  const doc = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}">` +
    `<foreignObject x="0" y="0" width="100%" height="100%">${xml}</foreignObject></svg>`;
  const img = new Image();
  img.decoding = "sync";
  img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(doc)}`;
  await img.decode();
  const out = document.createElement("canvas");
  out.width = W * scale; out.height = H * scale;
  const g = out.getContext("2d")!;
  g.scale(scale, scale);
  g.drawImage(img, 0, 0, W, H);
  return out;
}

async function dataUrl(url: string): Promise<string> {
  const res = await fetch(url, {mode: "cors", credentials: "omit"});
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const blob = await res.blob();
  return new Promise((ok, fail) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result)); r.onerror = () => fail(r.error);
    r.readAsDataURL(blob);
  });
}
