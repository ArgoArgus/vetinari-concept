/** <pg-dashboard name="...">: a published dashboard (docs/dashboards-plan.md), drawn from its layout: a freeform
 *  canvas (columns of GRID, rows of ROW px) and left/right drawers whose state follows what is selected. Every
 *  tile is a <pg-widget>; a widget gets its name (and so fetches) only when it is shown. */

import type {Dashboard, DeviceLayout, Device, Filter, ItemSpec, Params} from "../types";
import {tenantToken} from "../token";
import {apiFetch, apiUrl} from "../api";
import {THEME_ATTRS, isDark, themeDocs} from "../theme";
import {el} from "../dom";
import {DEVICES, GRID, PASS, ROW, asList} from "./constants";
import {dashSheet} from "./styles";
import {flow, type Placed} from "./flow";
import {filtersNode} from "./filters";
import {drawer, fit, show, type Drawer, type Side} from "./drawers";
import {exportPdf, openExport, save, settings, type ExportOptions} from "./export";

type PgWidgetNode = HTMLElement & { starKeys?: string[] };

export class PgDashboard extends HTMLElement {
  static get observedAttributes(): string[] { return ["name", "device", "theme", "controls"]; }

  root: HTMLDivElement;
  tick = 0;
  /** The dashboard as the API answered it (or as given: the builder's preview). */
  dash: Dashboard | null = null;
  given: Dashboard | null = null;
  current: { device: Device; derived: boolean; layout: DeviceLayout } | null = null;
  items = new Map<string, { spec: ItemSpec; node: HTMLElement }>();
  /** filter id -> the value chosen (null: the widgets' default, or All). */
  filterValues: Record<string, string | null> = {};
  /** filter id -> the label of the value chosen (kept while a lookup's options reload). */
  filterLabels: Record<string, string | null> = {};
  /** item id -> its latest selection (t: order). */
  selection: Record<string, { params: Params; t: number }> = {};
  /** filter id -> reloads of its dropdowns' options (filters it depends on changed). */
  reloads: Record<string, (() => void)[]> = {};
  drawers: Partial<Record<Side, Drawer>> = {};
  foldButton: HTMLButtonElement | null = null;
  private flowing: ResizeObserver | null = null;
  private abort: AbortController | null = null;
  private htmlObserver?: MutationObserver;
  private sizeObserver?: ResizeObserver;
  private media?: MediaQueryList;
  private onMedia?: () => void;
  private onSelect?: (e: Event) => void;

  constructor() {
    super();
    const shadow = this.attachShadow({mode: "open"});
    shadow.adoptedStyleSheets = [dashSheet()];
    this.root = el("div", {class: "pgd", part: "root"});
    shadow.append(this.root);
  }

  connectedCallback(): void {
    this.htmlObserver = new MutationObserver(() => this.applyTheme());
    for (const doc of themeDocs())
      for (const n of [doc.documentElement, doc.body])
        if (n) this.htmlObserver.observe(n, {attributes: true, attributeFilter: THEME_ATTRS});
    this.media = matchMedia("(prefers-color-scheme: dark)");
    this.onMedia = () => this.applyTheme();
    this.media.addEventListener("change", this.onMedia);
    // Auto device: a different device type at the new width draws the dashboard again.
    this.sizeObserver = new ResizeObserver(() => { if (this.dash && this.device() !== this.current?.device) this.build(); });
    this.sizeObserver.observe(this);
    this.onSelect = (e) => this.selected(e as CustomEvent);
    this.shadowRoot!.addEventListener("pg-widget:select", this.onSelect);
    this.applyTheme();
    void this.load();
  }

  disconnectedCallback(): void {
    this.htmlObserver?.disconnect(); this.sizeObserver?.disconnect();
    if (this.onMedia) this.media?.removeEventListener("change", this.onMedia);
    if (this.onSelect) this.shadowRoot!.removeEventListener("pg-widget:select", this.onSelect);
    this.abort?.abort();
  }

  attributeChangedCallback(name: string, old: string | null, value: string | null): void {
    if (!this.isConnected || old === value) return;
    if (name === "theme") {
      this.applyTheme();
      this.shadowRoot!.querySelectorAll("pg-widget").forEach((w) => (value ? w.setAttribute("theme", value) : w.removeAttribute("theme")));
    } else if (name === "device" || name === "controls") { if (this.dash) this.build(); }
    else void this.load();
  }

  get dark(): boolean { return isDark(this); }
  applyTheme(): void { this.root.classList.toggle("dark", this.dark); }

  /** desktop | tablet | phone: the device attribute, else by the element's width. */
  device(): Device {
    const forced = this.getAttribute("device");
    if ((DEVICES as readonly string[]).includes(forced || "")) return forced as Device;
    const w = this.clientWidth || window.innerWidth;
    return w < 640 ? "phone" : w < 1024 ? "tablet" : "desktop";
  }

  emit(kind: string, detail: unknown): void {
    this.dispatchEvent(new CustomEvent(`pg-dashboard:${kind}`, {detail, bubbles: true, composed: true}));
  }

  notice(title: string, text: string): void {
    this.root.replaceChildren(el("div", {class: "notice", role: "status"}, el("div", {}, el("b", {text: title}), text)));
  }

  async load(): Promise<void> {
    const name = this.getAttribute("name");
    if (!name && this.given) { this.setDashboard(this.given); return; }
    if (!name) { this.notice("No dashboard", "pg-dashboard needs a name attribute."); return; }
    this.abort?.abort();
    const abort = (this.abort = new AbortController());
    this.dash = null;
    this.notice("Loading…", "");
    let res: Response | undefined, body: Dashboard & { code?: string; message?: string };
    try {
      await tenantToken();
      const r = await apiFetch(apiUrl(this, `dashboards/${encodeURIComponent(name)}`), {signal: abort.signal});
      res = r;
      body = await r.json().catch(() => ({code: "bad_response", message: `HTTP ${r.status}`}));
    } catch (e) {
      if (abort.signal.aborted) return;
      body = {code: "network", message: String((e as Error).message || e)} as typeof body;
    }
    if (abort.signal.aborted) return;
    if (!res || !res.ok) {
      const detail = {code: body.code, message: body.message, status: res?.status};
      if (this.dispatchEvent(new CustomEvent("pg-dashboard:error", {detail, bubbles: true, composed: true, cancelable: true})))
        this.notice(res?.status === 404 ? "This dashboard isn't available" : "This dashboard couldn't be loaded",
          res?.status === 404 ? "" : body.message || "");
      else this.root.replaceChildren();
      return;
    }
    this.start(body);
    this.emit("loaded", {name: body.name, title: body.title, version: body.version, device: this.current?.device,
      unavailable: body.unavailable});
  }

  /** A dashboard to draw from scratch: no filter chosen, nothing selected. */
  private start(dash: Dashboard): void {
    this.dash = dash;
    this.filterValues = {};
    this.filterLabels = {};
    this.selection = {};
    this.reloads = {};
    this.build();
  }

  /** Draw the layout for the current device type (a derived one stacks the desktop canvas). */
  build(): void {
    if (!this.dash) return;
    const all = this.dash.layout.layouts || {};
    const device = this.device();
    let lay = all[device], derived = false;
    if (lay && lay.derived_from) { lay = all[lay.derived_from]; derived = true; }
    if (!lay) { lay = all.desktop; derived = device !== "desktop"; }
    this.current = {device, derived, layout: lay};
    this.items = new Map();
    this.foldButton = null;
    this.flowing?.disconnect();
    this.flowing = null;
    this.reloads = {};
    for (const d of Object.values(this.drawers)) d?.sized?.disconnect();
    this.drawers = {};
    const canvas = el("div", {class: "canvas", part: "canvas"});
    const cells = [...(lay.canvas || [])];
    if (derived) cells.sort((a, b) => Number(a.h === "fill") - Number(b.h === "fill") || (a.y || 0) - (b.y || 0) || (a.x || 0) - (b.x || 0));
    const placed: Placed[] = [];
    for (const spec of cells) {
      const node = this.item(spec, "canvas");
      if (!node) continue;
      const cell = el("div", {class: `cell ${spec.h === "fill" ? "fill" : spec.h === "auto" ? "auto" : ""}`, part: "cell"});
      if (!derived) {
        cell.style.left = `${((spec.x || 0) / GRID) * 100}%`;
        cell.style.width = `${((spec.w || GRID) / GRID) * 100}%`;
        cell.style.top = `${(spec.y || 0) * ROW}px`;
        const widget = node.localName === "pg-widget", framed = widget && !node.hasAttribute("frameless");
        if (spec.h === "fill") cell.style.bottom = "0";
        else if (spec.h !== "auto") {
          cell.style.height = `${(spec.h || 0) * ROW}px`;
          if (widget) node.setAttribute("stretch", "");
          if (framed) cell.classList.add("card");   // the gutter is between framed cards
        } else if (framed) cell.classList.add("card");
        cell.style.zIndex = String(spec.z || 0);
      }
      cell.append(node);
      canvas.append(cell);
      placed.push({spec, cell, node});
      if (node.localName === "pg-widget") this.activate(node);
    }
    if (!derived) this.flowing = flow(placed);
    const area = el("div", {class: "area"}, canvas);
    const board = el("div", {class: `board ${derived ? "derived" : ""}`});
    // The dashboard's controls (Export...): at the top bar's end, or in a bar of their own.
    const controls = this.controls();
    let top = lay.top ? this.topbar(lay.top.items || []) : null;
    if (controls) {
      if (top) top.append(controls);
      else top = el("div", {class: "topbar controls-only", part: "topbar"}, controls);
    }
    if (top) board.append(top);
    board.append(area);
    for (const side of ["left", "right"] as const) {
      const spec = lay[side];
      if (spec) area.append(drawer(this, side, spec, derived, canvas));
    }
    this.root.replaceChildren(board);
  }

  /** The bar fixed across the top (above the canvas and the drawers): its filters in a row. Left out when
   *  nothing in it has anything to offer. */
  private topbar(items: ItemSpec[]): HTMLElement | null {
    const bar = el("div", {class: "topbar", part: "topbar"});
    for (const it of items) { const n = this.item(it, "top"); if (n) bar.append(n); }
    if (!bar.children.length) return null;
    // On a narrow screen the filters fold behind one button (how many are set on it), not a third of the screen.
    const fold = el("button", {type: "button", class: "fold", part: "filters-toggle", "aria-expanded": "false",
      onclick: () => { const isOpen = bar.classList.toggle("open"); fold.setAttribute("aria-expanded", String(isOpen)); }});
    this.foldButton = fold;
    this.foldCount();
    bar.prepend(fold);
    return bar;
  }

  /** The dashboard's own controls, at the top bar's end: Export (when its layout allows it). A host page that puts
   *  them in its own chrome sets controls="none" and calls openExport() / exportPdf(). More (share, refresh) go here. */
  private controls(): HTMLElement | null {
    if (this.getAttribute("controls") === "none") return null;
    const box = el("div", {class: "controls", part: "controls", role: "toolbar", "aria-label": "Dashboard"});
    if (settings(this)) {
      const b = el("button", {type: "button", class: "control", part: "control control-export", title: "Export as PDF",
        onclick: () => this.openExport()});
      b.innerHTML = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" ' +
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v11m0 0-4-4m4 4 4-4M5 20h14"/></svg>';
      b.append(el("span", {text: "Export"}));
      box.append(b);
    }
    return box.children.length ? box : null;
  }

  /** Whether this dashboard lets its viewers export it (its layout's export.pdf, set in the builder). */
  get exportable(): boolean { return !!settings(this); }

  /** The export dialog: filters, what goes in, the page; then <name>.pdf. */
  openExport(): void { if (settings(this)) openExport(this); }

  /** Make the PDF without the dialog (a host page's own button): resolves to the file, saved unless save: false. */
  async exportPdf(options: ExportOptions & { save?: boolean } = {}): Promise<Blob> {
    const blob = await exportPdf(this, options);
    if (options.save !== false) save(blob, `${this.dash?.name || "dashboard"}.pdf`);
    this.emit("export", {name: this.dash?.name, format: "pdf", bytes: blob.size});
    return blob;
  }

  private foldCount(): void {
    if (!this.foldButton) return;
    const n = Object.values(this.filterValues).filter((v) => v !== null && v !== undefined && v !== "").length;
    this.foldButton.textContent = n ? `Filters · ${n} set` : "Filters";
  }

  /** A canvas, top bar or drawer item: a <pg-widget> (no name yet) or filters; null if the viewer can't use it. */
  item(spec: ItemSpec, where = "panel"): HTMLElement | null {
    if (spec.kind === "filters") {
      const node = filtersNode(this, spec, where);
      if (node) this.items.set(spec.id, {spec, node});
      return node;
    }
    if (!spec.widget || (this.dash?.unavailable || []).includes(spec.widget)) return null;
    const w = el("pg-widget", {"data-item": spec.id, "data-widget": spec.widget, part: `item item-${spec.id}`});
    for (const a of PASS) { const v = this.getAttribute(a); if (v !== null) w.setAttribute(a, v); }
    for (const [k, v] of Object.entries(spec.attrs || {})) {
      if (v === true) w.setAttribute(k, ""); else if (v !== false && v !== null && v !== undefined) w.setAttribute(k, String(v));
    }
    this.items.set(spec.id, {spec, node: w});
    return w;
  }

  /** Show a widget: its bound parameters first, then its name (so it fetches once, with them). A widget still
   *  missing a required parameter (a card before a location is picked) waits, hidden, instead of failing. */
  activate(w: HTMLElement): void {
    const it = this.items.get(w.dataset.item || "");
    if (!it) return;
    this.bind(it.spec, w);
    w.dataset.active = "1";
    this.gate(w);
  }

  private gate(w: HTMLElement): void {
    if (w.dataset.active !== "1") return;
    const missing = (this.dash?.needs?.[w.dataset.widget || ""] || []).filter((p) => !w.hasAttribute(p.replace(/_/g, "-")));
    w.hidden = missing.length > 0;
    if (!missing.length && !w.hasAttribute("name")) w.setAttribute("name", w.dataset.widget || "");
  }

  /** Set a widget's parameters from its bindings: fixed values, filters, and the latest selection in its sources. */
  private bind(spec: ItemSpec, w: PgWidgetNode): void {
    const set = (param: string, v: unknown) => {
      const attr = param.replace(/_/g, "-");
      if (v === null || v === undefined || v === "") w.removeAttribute(attr);
      else w.setAttribute(attr, typeof v === "object" ? JSON.stringify(v) : String(v));
    };
    for (const [param, b] of Object.entries(spec.params || {})) {
      if (!b) continue;
      if ("value" in b) set(param, b.value);
      else if ("filter" in b) set(param, this.filterValues[b.filter]);
      else if ("from" in b) {
        const latest = asList(b.from).map((f) => this.selection[f]).filter(Boolean).sort((a, c) => c.t - a.t)[0];
        if (param === "*") {
          const now = latest ? latest.params : {};
          for (const k of w.starKeys || []) if (!(k in now)) set(k, null);
          for (const [k, v] of Object.entries(now)) set(k, v);
          w.starKeys = Object.keys(now);
        } else if (latest && (b.param || param) in latest.params) set(param, latest.params[b.param || param]);
      }
    }
  }

  private rebind(test: (spec: ItemSpec) => boolean): void {
    for (const {spec, node} of this.items.values())
      if (node.localName === "pg-widget" && node.dataset.active === "1" && test(spec)) { this.bind(spec, node); this.gate(node); }
    for (const [side, d] of Object.entries(this.drawers) as [Side, Drawer][]) if (d.current) fit(this, side);
  }

  /** The `params` attribute's values (the builder's preview passes _tenant and _dash this way). */
  passParams(): Params {
    try { return JSON.parse(this.getAttribute("params") || "{}") || {}; } catch { return {}; }
  }

  /** A filter's value chosen: every dropdown of it agrees, the widgets bound to it follow, drawers go home. */
  pick(f: Filter, v: string | null): void {
    if ((this.filterValues[f.id] || null) === (v || null)) return;
    this.filterValues[f.id] = v;
    this.filterLabels[f.id] = null;
    [...this.shadowRoot!.querySelectorAll<HTMLSelectElement>("select[data-filter]")].filter((s) => s.dataset.filter === f.id).forEach((s) => {
      if (v && ![...s.options].some((o) => o.value === v)) s.append(el("option", {value: v, text: v}));
      s.value = v || "";
      s.classList.toggle("set", !!v);
      if (v && s.selectedOptions[0]) this.filterLabels[f.id] = s.selectedOptions[0].textContent;
    });
    this.foldCount();
    this.rebind((spec) => Object.values(spec.params || {}).some((b) => !!b && "filter" in b && b.filter === f.id));
    for (const [side, d] of Object.entries(this.drawers) as [Side, Drawer][]) show(this, side, d.home);
    this.emit("filter", {filter: f.id, dimension: f.dimension || null, value: v});
    // Filters whose options depend on this one ask again (and let go of a value that no longer fits).
    for (const g of this.dash?.filters || [])
      if (g.id !== f.id && Object.values(g.depends || {}).includes(f.id)) for (const reload of this.reloads[g.id] || []) reload();
  }

  /** A selection in one of the widgets: the widgets bound to it follow, and a drawer state that waits for it shows. */
  private selected(e: CustomEvent<{ params?: Params | null }>): void {
    const w = e.target as HTMLElement | null;
    const id = w?.dataset?.item;
    const params = e.detail && e.detail.params;
    if (!id || !params) return;
    this.selection[id] = {params, t: ++this.tick};
    this.emit("select", {item: id, widget: w?.dataset.widget, params});
    // Filters that follow a selection here: a click on a chart narrows the whole page.
    for (const f of this.dash?.filters || []) {
      const fo = f.follow;
      if (fo && asList(fo.from).includes(id) && fo.param in params) {
        const v = params[fo.param];
        this.pick(f, v === null || v === undefined || v === "" ? null : String(v));
      }
    }
    this.rebind((spec) => Object.values(spec.params || {}).some((b) => !!b && "from" in b && asList(b.from).includes(id)));
    for (const [side, d] of Object.entries(this.drawers) as [Side, Drawer][]) {
      const st = d.spec.states.find((s) => s.when && asList(s.when.from).includes(id) &&
        asList(s.when.param).some((p) => params[p] !== null && params[p] !== undefined && params[p] !== ""));
      if (st) show(this, side, st.id);
    }
  }

  /** Draw a dashboard given as data ({layout, filters, unavailable}, as the API answers it) instead of one
   *  loaded by name: the gallery's builder previews its draft this way. */
  setDashboard(dash: Dashboard): void {
    this.given = dash;
    this.start(dash);
  }

  /** Load again (a new tenant token, or the dashboard was republished). */
  refresh(): void { void this.load(); }

  /** The dashboards this page (its embed key, and tenant) may open: [{name, title, description, audience, devices}]. */
  static async list({key, api}: { key?: string; api?: string } = {}): Promise<unknown[]> {
    const host = el("div", {});
    if (key) host.setAttribute("embed-key", key);
    if (api) host.setAttribute("api", api);
    const res = await apiFetch(apiUrl(host, "dashboards"));
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(body.message || `HTTP ${res.status}`), {code: body.code, status: res.status});
    return body.dashboards || [];
  }
}
