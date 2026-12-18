/** A dashboard as a PDF, made in the browser: each widget drawn as it shows (snapshot(), the widgets' Save), laid
 *  out on pages as on the canvas (bands of widgets side by side; a page breaks between bands, never through a
 *  widget), under a header with the dashboard's title and the filters chosen. Allowed when the dashboard's layout
 *  says so (export.pdf, set in the builder); the dialog lets the viewer set the filters (the dashboard follows),
 *  leave widgets out, and pick the page and the colours. */

import type {ExportSettings, ItemSpec} from "../types";
import type {PgDashboard} from "./element";
import type {PgWidget} from "../widget/element";
import {el} from "../dom";
import {snapshot} from "../widget/actions";
import {Pdf, jpegOf} from "../pdf";
import {filtersNode} from "./filters";

export interface ExportOptions {
  /** Item ids to leave out (else the dashboard's export.leave_out). */
  leaveOut?: string[];
  /** The sidebar's widgets (a drawer open now), after the canvas. */
  sidebar?: boolean;
  size?: "a4" | "letter";
  orientation?: "landscape" | "portrait";
  /** light: redrawn light for printing; screen: as the page shows them. */
  colours?: "light" | "screen";
  title?: string;
  /** Progress: (done, of). */
  progress?: (done: number, of: number) => void;
}

const SIZES = {a4: [842, 595], letter: [792, 612]} as const;   // points, landscape

export function settings(d: PgDashboard): ExportSettings | null {
  const s = d.dash?.layout.export;
  return s && s.pdf ? s : null;
}

/** The canvas's widgets that show now (not hidden, not waiting for a selection), in reading order. */
function canvasWidgets(d: PgDashboard): {id: string; node: PgWidget; label: string}[] {
  const out: {id: string; node: PgWidget; label: string}[] = [];
  for (const [id, it] of d.items) {
    const n = it.node as PgWidget;
    if (n.localName !== "pg-widget" || !n.closest(".canvas") || n.hidden || !n.hasAttribute("name")) continue;
    out.push({id, node: n, label: label(it.spec, n)});
  }
  const top = (n: HTMLElement) => n.getBoundingClientRect();
  return out.sort((a, b) => top(a.node).top - top(b.node).top || top(a.node).left - top(b.node).left);
}

function label(spec: ItemSpec, n: PgWidget): string {
  const h = spec.attrs?.header;
  return typeof h === "string" && h !== "none" ? h : n.layout?.title || spec.widget || spec.id;
}

/** The drawer open now with widgets in it (its title and widgets), if any. */
function sidebar(d: PgDashboard): {title: string; nodes: PgWidget[]} | null {
  for (const dr of Object.values(d.drawers)) {
    if (!dr || !dr.open || !dr.current) continue;
    const body = dr.bodies[dr.current];
    const nodes = [...(body?.querySelectorAll<PgWidget>("pg-widget[name]") || [])].filter((n) => !n.hidden &&
      !(n.dataset.state === "empty" && n.getAttribute("empty") === "hide"));
    if (nodes.length) return {title: dr.bar.querySelector(".title")?.textContent?.trim() || "Sidebar", nodes};
  }
  return null;
}

/** "Region: North · Months: Last 12 months": every filter as its dropdown shows it. */
function filterSummary(d: PgDashboard): string {
  return (d.dash?.filters || []).map((f) => {
    const sel = d.shadowRoot!.querySelector<HTMLSelectElement>(`select[data-filter="${CSS.escape(f.id)}"]`);
    const shown = sel?.selectedOptions[0]?.textContent || d.filterLabels[f.id] || d.filterValues[f.id] || "All";
    return `${f.label || f.id}: ${shown}`;
  }).join("  ·  ");
}

const frames = (n = 2) => new Promise<void>((ok) => { const go = (k: number) => (k ? requestAnimationFrame(() => go(k - 1)) : ok()); go(n); });

/** Until every one of these widgets has drawn (or failed), at most `ms`. */
async function settled(nodes: HTMLElement[], ms = 20000): Promise<void> {
  const t0 = performance.now();
  while (nodes.some((n) => n.dataset.state === "loading") && performance.now() - t0 < ms)
    await new Promise((ok) => setTimeout(ok, 150));
  await frames();
}

/** Make the PDF and save it as <dashboard>.pdf. */
export async function exportPdf(d: PgDashboard, o: ExportOptions = {}): Promise<Blob> {
  const s = settings(d);
  if (!s) throw new Error("this dashboard doesn't allow exporting (its builder's Export setting)");
  const leave = new Set(o.leaveOut ?? s.leave_out ?? []);
  const items = canvasWidgets(d).filter((x) => !leave.has(x.id));
  const side = o.sidebar ? sidebar(d) : null;
  const all = [...items.map((x) => x.node), ...(side?.nodes || [])];
  const light = (o.colours || "light") === "light";
  const theme = d.getAttribute("theme");
  const [pw, ph] = (o.orientation || s.orientation || "landscape") === "portrait"
    ? [SIZES[o.size || "a4"][1], SIZES[o.size || "a4"][0]] : SIZES[o.size || "a4"];
  try {
    if (light && d.dark) {
      d.setAttribute("theme", "light");            // every widget follows; charts and maps draw again
      await frames(3);
      if (all.some((n) => (n.layout?.blocks || []).some((b) => b.type === "map"))) await new Promise((ok) => setTimeout(ok, 1500));
    }
    await settled(all);
    const dark = !light && d.dark;
    const ink = dark ? "#f3f4f6" : "#111827", muted = dark ? "#9ca3af" : "#6b7280", paper = dark ? "#121212" : "#ffffff";

    // Each widget drawn, with where it sits on the canvas (CSS pixels from the canvas's top left).
    const canvas = d.shadowRoot!.querySelector<HTMLElement>(".canvas")!;
    const cr = canvas.getBoundingClientRect();
    type Shot = {x: number; y: number; w: number; h: number; img: Awaited<ReturnType<typeof jpegOf>>};
    const shots: Shot[] = [];
    let done = 0;
    o.progress?.(0, all.length);
    for (const it of items) {
      const r = it.node.getBoundingClientRect();
      const img = await jpegOf(await snapshot(it.node, 2));
      shots.push({x: r.left - cr.left, y: r.top - cr.top + canvas.scrollTop, w: r.width, h: r.height, img});
      o.progress?.(++done, all.length);
    }
    // Bands: widgets whose rows overlap stay together (side by side, as on the canvas).
    const bands: {top: number; bottom: number; shots: Shot[]}[] = [];
    for (const sh of [...shots].sort((a, b) => a.y - b.y)) {
      const last = bands[bands.length - 1];
      if (last && sh.y < last.bottom - 2) { last.shots.push(sh); last.bottom = Math.max(last.bottom, sh.y + sh.h); }
      else bands.push({top: sh.y, bottom: sh.y + sh.h, shots: [sh]});
    }
    // The sidebar's widgets, stacked, after the canvas (at the drawer's width, as on screen).
    let sideBand: {title: string; shots: Shot[]; w: number; h: number} | null = null;
    if (side) {
      let y = 0, w = 0;
      const sideShots: Shot[] = [];
      for (const n of side.nodes) {
        const r = n.getBoundingClientRect();
        const img = await jpegOf(await snapshot(n, 2));
        sideShots.push({x: 0, y, w: r.width, h: r.height, img});
        y += r.height + 12; w = Math.max(w, r.width);
        o.progress?.(++done, all.length);
      }
      sideBand = {title: side.title, shots: sideShots, w, h: y - 12};
    }

    // Pages: a header (the title and the filters on the first, the title on the rest), the bands, a footer.
    const M = 28, title = o.title || d.dash?.title || d.dash?.name || "Dashboard";
    const filters = filterSummary(d);
    const when = new Date().toLocaleString(undefined, {dateStyle: "medium", timeStyle: "short"});
    const width = pw - 2 * M;
    const left = Math.min(...shots.map((x) => x.x), Infinity), right = Math.max(...shots.map((x) => x.x + x.w), -Infinity);
    const k = shots.length ? width / Math.max(1, right - left) : 1;     // points per CSS pixel: the canvas fills the width
    const pdf = new Pdf();
    let y = 0;
    const newPage = () => {
      pdf.page(pw, ph).rect(0, 0, pw, ph, paper);
      const first = pdf.count === 1;
      pdf.text(Pdf.fit(title, first ? 18 : 11, width - 160, true), M, M + (first ? 16 : 10), first ? 18 : 11, ink, true);
      if (first) {
        pdf.text(Pdf.fit(when, 9, 160), pw - M - Math.min(160, Pdf.width(when, 9)), M + 14, 9, muted);
        if (filters) pdf.text(Pdf.fit(filters, 9, width), M, M + 34, 9, muted);
        y = M + (filters ? 48 : 30);
      } else y = M + 22;
      pdf.rect(M, y - 6, width, 0.6, dark ? "#333333" : "#e5e7eb");
    };
    const bottom = ph - M - 14;
    newPage();
    for (const b of bands) {
      let scale = k, h = (b.bottom - b.top) * k;
      const room = bottom - (M + 22);
      if (h > room) { scale = k * (room / h); h = room; }        // a band taller than a page: smaller, whole
      if (y + h > bottom) {
        // A band that nearly fits what is left of the page takes it a little smaller (to 75%) rather than a new page.
        const left = bottom - y, f = left / h;
        if (f >= 0.75) { scale *= f; h = left; } else newPage();
      }
      const offset = (width - (right - left) * scale) / 2;
      for (const sh of b.shots)
        pdf.jpeg(sh.img, M + offset + (sh.x - left) * scale, y + (sh.y - b.top) * scale, sh.w * scale, sh.h * scale);
      y += h + 8;
    }
    if (sideBand) {
      const scale = Math.min(k, width / Math.max(1, sideBand.w));
      const room = bottom - y - 20;
      if (sideBand.h * scale > room) newPage();
      pdf.text(sideBand.title, M, y + 10, 11, ink, true);
      y += 18;
      for (const sh of sideBand.shots) {
        let f = 1, h = sh.h * scale;
        if (y + h > bottom) { if ((bottom - y) / h >= 0.75) { f = (bottom - y) / h; h *= f; } else newPage(); }
        pdf.jpeg(sh.img, M, y, sh.w * scale * f, h);
        y += h + 8;
      }
    }
    // Footers, now the page count is known.
    for (let i = 0; i < pdf.count; i++) {
      const foot = `Page ${i + 1} of ${pdf.count}`;
      pdf.goto(i).text(foot, pw - M - Pdf.width(foot, 8), ph - M + 4, 8, muted)
        .text(Pdf.fit(title, 8, width - 120), M, ph - M + 4, 8, muted);
    }
    return new Blob([pdf.bytes() as BlobPart], {type: "application/pdf"});
  } finally {
    if (theme === null) d.removeAttribute("theme"); else if (d.getAttribute("theme") !== theme) d.setAttribute("theme", theme);
    if (light && theme !== d.getAttribute("theme")) await frames();
  }
}

// --- the dialog: set the filters, pick what goes in and the page, export ---------------------------------

/** The export dialog over the dashboard (in its shadow root: the top layer, the dashboard's look). */
export function openExport(d: PgDashboard): void {
  const s = settings(d);
  if (!s) return;
  d.shadowRoot!.querySelector("dialog.export")?.remove();
  const leave = new Set(s.leave_out || []);
  const check = (name: string, text: string, on: boolean, value = "") => el("label", {class: "check"},
    el("input", {type: "checkbox", name, value, checked: on}), el("span", {text}));
  const radio = (name: string, value: string, text: string, on: boolean) => el("label", {class: "check"},
    el("input", {type: "radio", name, value, checked: on}), el("span", {text}));
  const items = canvasWidgets(d);
  const side = sidebar(d);
  // The dashboard's own filters, live: what is chosen here the dashboard (and so the PDF) shows.
  const filters = filtersNode(d, {id: "__export", kind: "filters"} as ItemSpec, "panel");
  const status = el("p", {class: "status", "aria-live": "polite"});
  const go = el("button", {type: "submit", class: "primary", text: "Export PDF"}) as HTMLButtonElement;
  const form = el("form", {method: "dialog", class: "export-form"},
    el("div", {class: "export-head"}, el("h2", {text: "Export as PDF", tabindex: "-1", autofocus: ""}),
      el("button", {type: "button", class: "x", "aria-label": "Close", title: "Close", text: "✕", onclick: () => dlg.close()})),
    el("div", {class: "export-body"},
      filters ? el("section", {}, el("h3", {text: "Filters"}),
        el("p", {class: "note", text: "The dashboard follows what you choose here."}), filters) : null,
      el("section", {}, el("h3", {text: "Include"}),
        el("div", {class: "checks cols"}, ...items.map((x) => check("item", x.label, !leave.has(x.id), x.id))),
        side ? el("div", {class: "checks"}, check("sidebar", `The sidebar: ${side.title}`, false)) : null),
      el("section", {class: "page"}, el("h3", {text: "Page"}),
        el("div", {class: "checks"}, radio("orientation", "landscape", "Landscape", (s.orientation || "landscape") === "landscape"),
          radio("orientation", "portrait", "Portrait", s.orientation === "portrait")),
        el("div", {class: "checks"}, radio("size", "a4", "A4", true), radio("size", "letter", "Letter", false)),
        el("div", {class: "checks"}, radio("colours", "light", "Light, for printing", true),
          radio("colours", "screen", "As on screen", false)))),
    el("div", {class: "export-foot"}, status,
      el("button", {type: "button", text: "Cancel", onclick: () => dlg.close()}), go));
  const dlg = el("dialog", {class: "export", "aria-label": "Export as PDF"}, form) as HTMLDialogElement;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const data = new FormData(form);
    const chosen = new Set(data.getAll("item").map(String));
    const opts: ExportOptions = {
      leaveOut: items.filter((x) => !chosen.has(x.id)).map((x) => x.id), sidebar: data.has("sidebar"),
      orientation: data.get("orientation") as ExportOptions["orientation"], size: data.get("size") as ExportOptions["size"],
      colours: data.get("colours") as ExportOptions["colours"],
      progress: (n, of) => { status.textContent = `Drawing ${n} of ${of}…`; },
    };
    if (!chosen.size && !opts.sidebar) { status.textContent = "Pick at least one widget."; return; }
    form.querySelectorAll<HTMLInputElement | HTMLButtonElement | HTMLSelectElement>("input, button, select").forEach((x) => { x.disabled = true; });
    dlg.classList.add("busy");
    try {
      const blob = await exportPdf(d, opts);
      save(blob, `${d.dash?.name || "dashboard"}.pdf`);
      d.emit("export", {name: d.dash?.name, format: "pdf", bytes: blob.size, left_out: opts.leaveOut});
      dlg.close();
    } catch (err) {
      status.textContent = `Couldn't make the PDF: ${(err as Error).message || err}`;
      console.warn("pg-dashboard: export failed", err);
      form.querySelectorAll<HTMLInputElement | HTMLButtonElement | HTMLSelectElement>("input, button, select").forEach((x) => { x.disabled = false; });
      dlg.classList.remove("busy");
    }
  });
  dlg.addEventListener("click", (e) => { if (e.target === dlg && !dlg.classList.contains("busy")) dlg.close(); });
  dlg.addEventListener("cancel", (e) => { if (dlg.classList.contains("busy")) e.preventDefault(); });
  dlg.addEventListener("close", () => dlg.remove());
  d.root.append(dlg);
  dlg.showModal();
}

export function save(blob: Blob, name: string): void {
  const a = el("a", {href: URL.createObjectURL(blob), download: name});
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}
