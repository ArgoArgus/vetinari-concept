/** The editor page (/d/<name>): it loads the dashboard and what it is edited with, lays out the palette, the stage
 *  and the inspector, and draws the toolbar; the keyboard shortcuts. */

import {C, clone, fill, h, option, pill, select, type Ev, type Kid} from "../ui";
import {call} from "./api";
import {DEVICES, GRID, S, findItem} from "./state";
import type {Device, EditorLayout, Problem, Tenant, WidgetMeta} from "./types";
import {change, duplicate, removeItem, save, select_, undoRedo} from "./edit";
import {changes, openPublish} from "./publish";
import {confirmDiscard, openShortcuts} from "./dialogs";
import {renderPalette} from "./palette";
import {renderStage} from "./stage";
import {renderInspector} from "./inspector";

// The palette (left) and the inspector (right) fold to a rail, so the canvas can take the width. Remembered in
// this browser only (a viewer's convenience; nothing breaks without it).
const FOLD_KEY = "vetinari-builder-folded";
export const folded: { left: boolean; right: boolean } = (() => {
  try { return {left: false, right: false, ...JSON.parse(localStorage.getItem(FOLD_KEY) || "{}")}; }
  catch { return {left: false, right: false}; }
})();
function fold(side: "left" | "right", on = !folded[side]): void {
  folded[side] = on;
  try { localStorage.setItem(FOLD_KEY, JSON.stringify(folded)); } catch { /* private mode: not remembered */ }
  render();
}
// Literal class names (Tailwind finds them in this file): the columns for each combination.
const COLUMNS: Record<string, string> = {
  "open/open": "grid-cols-[260px_minmax(0,1fr)_360px]", "folded/open": "grid-cols-[44px_minmax(0,1fr)_360px]",
  "open/folded": "grid-cols-[260px_minmax(0,1fr)_44px]", "folded/folded": "grid-cols-[44px_minmax(0,1fr)_44px]",
};

/** A folded column: a rail with a button to open it again (and what it holds, written down the rail). */
export function rail(side: "left" | "right", label: string, extra: Kid = null): HTMLElement {
  return h("button", {type: "button", onclick: () => fold(side, false),
    class: `flex h-full w-full flex-col items-center gap-3 rounded-radius py-2 ${C.muted} hover:bg-surface-alt hover:text-on-surface-strong
      dark:hover:bg-surface-dark dark:hover:text-on-surface-dark-strong`,
    title: `Open ${label} (${side === "left" ? "[" : "]"})`, "aria-label": `Open ${label}`},
  h("span", {class: "text-base leading-none", text: side === "left" ? "»" : "«"}),
  h("span", {class: "text-[11px] font-semibold uppercase tracking-wider [writing-mode:vertical-rl]", text: label}), extra);
}
export const foldButton = (side: "left" | "right", label: string): HTMLButtonElement => h("button", {type: "button",
  class: `${C.icon} border ${C.line} shrink-0 hover:text-on-surface-strong dark:hover:text-on-surface-dark-strong`,
  title: `Fold ${label} (${side === "left" ? "[" : "]"})`, "aria-label": `Fold ${label}`, text: side === "left" ? "«" : "»",
  onclick: () => fold(side, true)});

interface Loaded {
  layout: EditorLayout;
  version: { version: number; status: "draft" | "published" | "discarded"; by?: string; at?: string };
  published: { version: number } | null;
  problems?: Problem[];
  matched?: string[];
  assignments?: unknown[];
}

export async function dashboardPage(): Promise<void> {
  try {
    const [who, d, w, dims, tenants, embeds] = await Promise.all([
      call<{ editor: boolean }>("GET", "/whoami"), call<Loaded>("GET", `/dashboards/${encodeURIComponent(S.name)}`),
      call<{ widgets: WidgetMeta[] }>("GET", "/widgets"),
      call("GET", "/dimensions").catch(() => ({dimensions: {}, providers: []})),
      call<{ tenants: Tenant[] }>("GET", "/tenants").catch(() => ({tenants: []})), call("GET", "/embeds").catch(() => [])]);
    S.editor = who.editor;
    S.dash = d as typeof S.dash;
    S.layout = clone(d.layout);
    S.layout.layouts ||= {desktop: {canvas: []}};
    S.version = d.version.version;
    S.status = d.version.status;
    S.published = d.published;
    // What is published now, to say what the draft changes (the same version: nothing to fetch).
    S.publishedLayout = !d.published ? null : d.published.version === d.version.version ? clone(d.layout)
      : (await call<Loaded>("GET", `/dashboards/${encodeURIComponent(S.name)}`, undefined, {version: d.published.version}).catch(() => null))?.layout || null;
    S.problems = d.problems || [];
    S.matched = d.matched || [];
    S.draftInfo = d.version.status === "draft" ? {version: d.version.version, by: d.version.by, at: d.version.at} : null;
    for (const m of w.widgets) S.widgets.set(m.name, m);
    S.dims = dims.dimensions || {};
    S.providers = dims.providers || [];
    S.tenants = (tenants.tenants || []).filter((t) => t.current);
    S.embeds = embeds;
  } catch (e) {
    fill(document.getElementById("b-toolbar")!, h("span", {class: C.err, text: (e as Error).message}));
    return;
  }
  // A draft with unpublished changes was already there (someone's, or an earlier session's): ask before the first edit.
  S.askDraft = !!(S.editor && S.draftInfo && S.published && changes().length);
  window.addEventListener("resize", () => renderStage());
  document.addEventListener("keydown", keys);
  window.addEventListener("beforeunload", (e) => { if (S.saving === "unsaved" || S.saving === "saving") e.preventDefault(); });
  render();
}

/** Draw everything: the columns, then the toolbar, palette, stage and inspector. */
export function render(): void {
  // Preview gives the dashboard the whole width (the palette and the inspector are for editing).
  const preview = S.mode === "preview";
  const work = document.getElementById("b-work")!;
  work.className = `grid min-h-0 flex-1 grid-rows-[minmax(0,1fr)] ${preview ? "grid-cols-1" : COLUMNS[`${folded.left ? "folded" : "open"}/${folded.right ? "folded" : "open"}`]}`;
  for (const [id, side] of [["b-palette", "left"], ["b-inspector", "right"]] as const) {
    const col = document.getElementById(id)!;
    col.classList.toggle("p-3", !folded[side] || preview);
    col.classList.toggle("p-1", folded[side] && !preview);
    col.hidden = preview;
  }
  if (S.tenant === null) S.tenant = S.layout.audience === "tenant" ? (S.matched[0] || "") : "";
  renderToolbar(); renderPalette(); renderStage(); renderInspector();
}

/** The save state and the version pills. */
export function status(): void {
  const el = document.getElementById("b-save");
  if (!el) return;
  const s = S.saving;
  el.className = `shrink-0 text-xs ${s.startsWith("error") ? "text-danger" : C.muted}`;
  el.textContent = !S.editor ? "read-only (dashboard editors change it)" : s === "unsaved" ? "Unsaved changes…"
    : s === "saving" ? "Saving…" : s.startsWith("error") ? `Not saved: ${s.slice(7)}`
    : s === "saved" ? `Draft v${S.version} saved` : S.status === "published" ? "Up to date" : `Draft v${S.version}`;
  const ver = document.getElementById("b-ver");
  if (ver) fill(ver, ...versionPills());
}

function versionPills(): Kid[] {
  const errors = S.problems.filter((p) => p.level === "error").length;
  const n = changes().length;
  return [
    S.published ? h("span", {class: pill("ok"), text: `published v${S.published.version}`}) : h("span", {class: pill(), text: "not published"}),
    S.published && !n ? h("span", {class: pill(), text: "no unpublished changes"})
      : h("button", {type: "button", class: `${pill("warn")} cursor-pointer hover:brightness-110`, onclick: () => { void openPublish(); },
        title: "See what changed and publish", text: S.published ? `${n} unpublished change${n === 1 ? "" : "s"}` : `draft v${S.version}`}),
    S.editor && S.status === "draft" && S.published && n
      ? h("button", {type: "button", class: `${pill()} cursor-pointer hover:brightness-110`, text: "Discard draft",
        title: "Set the draft aside and go back to what is published (History can bring it back)", onclick: () => confirmDiscard()})
      : null,
    errors ? h("span", {class: pill("bad"), text: `${errors} error${errors > 1 ? "s" : ""}`}) : null,
  ];
}

/** A segmented control: [value, label] pairs, the current one pressed. */
export const seg = <V extends string>(items: [V, string][], current: V, onPick: (v: V) => void): HTMLElement =>
  h("span", {class: C.seg}, ...items.map(([v, text]) =>
    h("button", {type: "button", class: C.segBtn, "aria-pressed": String(v === current), text, onclick: () => onPick(v)})));

function renderToolbar(): void {
  const tenantSel = select({"aria-label": "Preview as", class: `${C.field} max-w-64 shrink-0`, onchange: (e: Ev) => { S.tenant = e.target.value; renderStage(); }},
    option("", "Preview as staff (no tenant)"),
    ...S.tenants.map((t) => option(t.tenant, `Preview as ${t.name}`, t.tenant === S.tenant)));
  fill(document.getElementById("b-toolbar")!,
    h("a", {href: "/dashboards", class: "shrink-0 text-sm text-cprimary-500 hover:underline dark:text-cprimary", text: "← Dashboards"}),
    h("h1", {class: `m-0 shrink-0 truncate text-lg font-bold ${C.ink}`, text: S.layout.title || S.name}),
    h("code", {class: `${C.code} shrink-0 whitespace-nowrap`, text: S.name}),
    h("span", {class: pill(S.layout.audience === "tenant" ? "ok" : ""), text: S.layout.audience === "tenant" ? "for tenants" : "internal"}),
    h("span", {id: "b-ver", class: "flex shrink-0 gap-1.5"}, ...versionPills()),
    h("span", {class: "flex-1"}),
    seg<Device>(DEVICES.map((d) => [d, d[0].toUpperCase() + d.slice(1)]), S.device, (d) => { S.device = d; S.sel = null; S.scrollTop = 0; render(); }),
    seg<"edit" | "preview">([["edit", "Edit"], ["preview", "Preview"]], S.mode, async (m) => { await save(); S.mode = m; S.viewing = null; render(); }),
    S.mode === "preview" && S.layout.audience === "tenant" ? tenantSel : null,
    h("span", {id: "b-save"}),
    // History (a panel in the settings column) and the editing shortcuts belong to Edit: Preview has neither
    S.mode === "preview" ? null : h("button", {type: "button", class: C.ghost, text: "History", onclick: () => select_({kind: "history"})}),
    S.mode === "preview" ? null : h("button", {type: "button", class: `${C.ghost} px-2.5 font-mono`, text: "?", title: "Keyboard shortcuts (?)",
      "aria-label": "Keyboard shortcuts", "aria-haspopup": "dialog", onclick: () => openShortcuts()}),
    S.editor ? h("button", {type: "button", class: `${C.primary} shrink-0`, text: "Publish…", "aria-haspopup": "dialog", onclick: () => { void openPublish(); }}) : null);
  status();
}

function keys(e: KeyboardEvent): void {
  if (e.defaultPrevented || document.querySelector("dialog[open]")) return;      // a dialog handles its own keys
  if ((e.target as Element | null)?.closest?.("input, textarea, select, [contenteditable]")) return;   // typing in a field
  const mod = e.ctrlKey || e.metaKey;
  if (!mod && S.mode !== "preview" && (e.key === "?" || (e.code === "Slash" && e.shiftKey))) { e.preventDefault(); openShortcuts(); return; }
  if (!mod && e.key === "/" && S.mode === "edit") {      // find a widget
    const f = document.querySelector<HTMLInputElement>(".js-pal-search");
    if (f) { e.preventDefault(); f.focus(); f.select(); return; }
  }
  if (S.mode !== "edit") return;
  if (mod && e.key.toLowerCase() === "z") { e.preventDefault(); undoRedo(!e.shiftKey); return; }
  if (mod && e.key.toLowerCase() === "y") { e.preventDefault(); undoRedo(false); return; }
  if (!mod && (e.key === "[" || e.key === "]")) { e.preventDefault(); fold(e.key === "[" ? "left" : "right"); return; }
  if (e.key === "Escape") {
    document.querySelectorAll<HTMLElement>(".js-pop").forEach((x) => { x.hidden = true; });
    if (S.sel) select_(null);
    return;
  }
  const item = S.sel?.kind === "item" ? findItem(S.sel.id) : null;
  if (!item) return;
  if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); removeItem(item.spec.id); return; }
  if (mod && e.key.toLowerCase() === "d") { e.preventDefault(); duplicate(item.spec.id); return; }
  const arrows: Record<string, [number, number]> = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
  if (item.where === "canvas" && arrows[e.key]) {
    e.preventDefault();
    const [dx, dy] = arrows[e.key].map((v) => v * (e.shiftKey ? 4 : 1));
    const sp = item.spec as import("./types").CanvasItem;
    change(() => {
      sp.x = Math.max(0, Math.min(GRID - sp.w, sp.x + dx));
      if (typeof sp.y === "number" && sp.h !== "fill") sp.y = Math.max(0, sp.y + dy);
    });
  }
}
