/** <pg-widget>: one widget, rendered by the widget API (attributes are its parameters; see embed.ts). */

import type {ApiError, Block, BlockCtx, Instance, Params, Render} from "../types";
import {BASE, DEFAULT_KEY} from "../script";
import {TOKEN, tenantToken, tokenClaims, tokenError, type TokenProvider} from "../token";
import {apiFetch} from "../api";
import {THEME_ATTRS, isDark, palette, themeDocs} from "../theme";
import {el, type Child} from "../dom";
import {fmt} from "../format";
import {RESERVED, snake} from "./attributes";
import {SETUP_CODES, WARNED} from "./setup";
import {sheet} from "./styles";
import {renderBlock} from "./blocks";
import {tools} from "./actions";

/** widget metadata URL -> the parameter names it takes (null: unknown, every attribute is sent). */
const META = new Map<string, Promise<Set<string> | null>>();

export interface Selection { block: string; title?: string | null; row: unknown; index: number | null; params: Params | null }

export class PgWidget extends HTMLElement {
  internals: ElementInternals | null;
  root: HTMLDivElement;
  instances = new Set<Instance>();
  timer: ReturnType<typeof setTimeout> | undefined;
  abort: AbortController | null = null;
  layout: Render | null = null;
  pgSelection?: Selection;
  /** Parameters a dashboard last set from a "*" binding (cleared when they're gone). */
  starKeys?: string[];
  private _dark?: boolean;
  private ignoredNote?: string;
  private attrObserver?: MutationObserver;
  private htmlObserver?: MutationObserver;
  private sizeObserver?: ResizeObserver;
  private visible?: IntersectionObserver | null;
  private media?: MediaQueryList;
  private onMedia?: () => void;
  private onFollowed?: (e: Event) => void;

  constructor() {
    super();
    try { this.internals = this.attachInternals(); } catch { this.internals = null; }
    const shadow = this.attachShadow({mode: "open"});
    shadow.adoptedStyleSheets = [sheet()];
    this.root = el("div", {class: "pg", part: "root"});
    shadow.append(this.root);
  }

  connectedCallback(): void {
    this.attrObserver = new MutationObserver((records) => {
      if (records.some((r) => r.attributeName === "theme")) this.applyTheme();
      // actions="view save": the buttons change, not the render
      if (records.some((r) => r.attributeName === "actions") && this.layout && this.dataset.state !== "error") this.render(this.layout);
      if (records.some((r) => !["theme", "style", "class", "data-state", "empty", "errors", "actions"].includes(r.attributeName || "")))
        this.schedule();
    });
    this.attrObserver.observe(this, {attributes: true});
    this.htmlObserver = new MutationObserver(() => this.applyTheme());
    for (const doc of themeDocs())
      for (const node of [doc.documentElement, doc.body])
        if (node) this.htmlObserver.observe(node, {attributes: true, attributeFilter: THEME_ATTRS});
    this.media = matchMedia("(prefers-color-scheme: dark)");
    this.onMedia = () => this.applyTheme();
    this.media.addEventListener("change", this.onMedia);
    this.sizeObserver = new ResizeObserver(() => {
      this.root.classList.toggle("narrow", this.clientWidth < 520);
      for (const i of this.instances) i.resize?.();
    });
    this.sizeObserver.observe(this);
    this.onFollowed = (e) => { void this.followed(e as CustomEvent); };
    document.addEventListener("pg-widget:select", this.onFollowed);
    this.applyTheme();
    if (this.getAttribute("loading") === "lazy" && "IntersectionObserver" in window) {
      const visible = new IntersectionObserver((entries) => {
        if (entries.some((e) => e.isIntersecting)) { visible.disconnect(); this.visible = null; void this.load(); }
      });
      this.visible = visible;
      visible.observe(this);
      this.skeleton();
    } else this.schedule(0);
  }

  disconnectedCallback(): void {
    this.attrObserver?.disconnect(); this.htmlObserver?.disconnect(); this.sizeObserver?.disconnect();
    this.visible?.disconnect();
    if (this.onMedia) this.media?.removeEventListener("change", this.onMedia);
    if (this.onFollowed) document.removeEventListener("pg-widget:select", this.onFollowed);
    this.abort?.abort();
    this.dispose();
  }

  /** theme="auto" (the page's, else the OS's), "light", "dark" or "class" (<html class="dark">). */
  get dark(): boolean { return isDark(this); }

  applyTheme(): void {
    const dark = this.dark;
    if (this._dark === dark) return;
    this._dark = dark;
    this.root.classList.toggle("dark", dark);
    for (const i of this.instances) i.theme?.(dark);
  }

  /** The widget's params: the `params` JSON, then attributes. With `known` (the names the widget takes),
   *  other attributes are left out, so what a framework or the page adds (hx-get, role, x-data,
   *  Razor's b-xyz) doesn't fail the render; they are listed once in the console. */
  params(known: Set<string> | null = null): Params {
    let out: Params = {};
    const raw = this.getAttribute("params");
    if (raw) { try { out = {...JSON.parse(raw)}; } catch (e) { console.warn("pg-widget: params isn't JSON", e); } }
    const ignored: string[] = [];
    for (const a of this.attributes) {
      const n = a.name;
      // on<event> handlers (onclick), but not parameters that start with "on" (only-open)
      if (RESERVED.has(n) || n.startsWith("data-") || n.startsWith("aria-") || /^on[a-z]+$/.test(n)) continue;
      if (known && !known.has(snake(n))) { ignored.push(n); continue; }
      out[snake(n)] = a.value;
    }
    if (ignored.length && known) {
      const note = `${this.getAttribute("name")}: ${ignored.join(", ")}`;
      if (this.ignoredNote !== note) {
        this.ignoredNote = note;
        console.info(`pg-widget ${this.getAttribute("name")}: not sending attribute(s) ${ignored.join(", ")}: ` +
          `not parameters of this widget (it takes ${[...known].join(", ") || "none"})`);
      }
    }
    return out;
  }

  schedule(delay = 150): void {
    clearTimeout(this.timer);
    if (this.visible) return;
    this.timer = setTimeout(() => { void this.load(); }, delay);
  }

  url(kind: string, extra: Params = {}, known: Set<string> | null = null): URL {
    const api = this.getAttribute("api") || `${BASE}/api/v1`;
    const base = new URL(api, location.href);
    const u = new URL(`${base.pathname.replace(/\/$/, "")}/widgets/${encodeURIComponent(this.getAttribute("name") || "")}/${kind}`,
      base);
    const key = this.getAttribute("embed-key") || DEFAULT_KEY;
    if (key && !this.getAttribute("api")) u.searchParams.set("key", key);
    const ref = this.getAttribute("ref");
    if (ref) u.searchParams.set("_ref", ref);
    for (const [k, v] of Object.entries({...this.params(known), ...extra}))
      if (v !== null && v !== undefined && v !== "") u.searchParams.set(k, String(v));
    return u;
  }

  async load(): Promise<void> {
    const inline = this.getAttribute("data-layout");
    if (inline) {
      try { this.render(JSON.parse(inline)); } catch (e) { this.fail({code: "bad_layout", message: String(e)}); }
      return;
    }
    if (!this.getAttribute("name")) { this.fail({code: "no_name", message: "pg-widget needs a name attribute"}); return; }
    // A hidden widget doesn't fetch (a page that shows it once it has its parameters, or only to some
    // tenants, shouldn't pay for renders nobody sees); removing `hidden` loads it.
    if (this.hidden) return;
    this.abort?.abort();
    const abort = (this.abort = new AbortController());
    if (!this.layout) this.skeleton();
    // A tenant page's token comes from the page's own backend: if that fails, say so (not "can't reach").
    try { await tenantToken(); } catch (e) {
      if (abort.signal.aborted) return;
      tokenError(e);
      this.fail({code: "token_unavailable", message: `The page couldn't get its tenant token (${(e as Error).message || e})`});
      return;
    }
    // Send only the attributes the widget takes (its parameter list is fetched once per page).
    const known = await this.accepted();
    if (abort.signal.aborted) return;
    const url = this.url("render", {}, known);
    const t0 = performance.now();
    let res: Response, body: Render & ApiError;
    for (let attempt = 0; ; attempt++) {
      try {
        res = await apiFetch(url, {signal: abort.signal});
        const status = res.status;
        body = await res.json().catch(() => ({code: "bad_response", message: `HTTP ${status}`}));
      } catch (e) {
        if (abort.signal.aborted) return;
        this.fail({code: "network", message: `Can't reach ${url.origin} (${(e as Error).message || e})`});
        return;
      }
      // Too many requests: wait as long as the server says (with a little spread, so a page's widgets
      // don't all come back at once), up to 3 times, keeping the loading state.
      if (res.status !== 429 || attempt >= 3) break;
      const wait = (Number(body.retry_after) || 2 ** attempt * 2) * 1000 * (1 + Math.random() * 0.25);
      await new Promise((ok) => setTimeout(ok, Math.min(wait, 65000)));
      if (abort.signal.aborted) return;
    }
    if (abort.signal.aborted) return;
    if (!res.ok) { this.fail(body, res.status); return; }
    this.render(body);
    this.emit("loaded", {name: body.widget, params: body.params, revision: body.revision, ref: body.ref,
      cached: body.cached, ms: Math.round(performance.now() - t0), empty: !!body.empty,
      empty_message: body.empty ? body.empty_message : null});
  }

  /** follow="<selector>": take the params of a matching widget's selection. */
  async followed(e: CustomEvent<{ params?: Params | null }>): Promise<void> {
    const sel = this.getAttribute("follow");
    const params = e.detail && e.detail.params;
    const from = e.target;
    if (!sel || !params || from === this || !(from instanceof Element) || !from.matches(sel)) return;
    const accepted = await this.accepted();
    const applied = Object.fromEntries(Object.entries(params).filter(([k]) => !accepted || accepted.has(k)));
    // Tell the page (before the attributes change) that what follows comes from `follow`.
    this.emit("follow", {from: from.id ? `#${from.id}` : from.getAttribute("name"), params: applied});
    for (const [k, v] of Object.entries(params)) {
      if (accepted && !accepted.has(k)) continue;
      const attr = k.replace(/_/g, "-");
      if (v === null || v === undefined || v === "") this.removeAttribute(attr);
      else this.setAttribute(attr, typeof v === "object" ? JSON.stringify(v) : String(v));
    }
  }

  /** The parameter names this widget takes (from the API; null if unknown). */
  async accepted(): Promise<Set<string> | null> {
    const u = this.url("x");
    u.pathname = u.pathname.replace(/\/x$/, "");
    for (const k of [...u.searchParams.keys()]) if (k !== "key" && k !== "_ref") u.searchParams.delete(k);
    const cacheKey = u.toString();
    if (!META.has(cacheKey)) {
      const names: Promise<Set<string> | null> = apiFetch(u)
        .then((r) => (r.ok ? r.json() : null))
        .then((m: { params: { name: string }[] } | null) => (m ? new Set(m.params.map((p) => p.name)) : null))
        .catch(() => null);
      META.set(cacheKey, names);
      // A failed lookup isn't kept: the next load asks again (until then every attribute is sent).
      void names.then((n) => { if (!n && META.get(cacheKey) === names) META.delete(cacheKey); });
    }
    return META.get(cacheKey) as Promise<Set<string> | null>;
  }

  emit(kind: string, detail: unknown): void {
    this.dispatchEvent(new CustomEvent(`pg-widget:${kind}`, {detail, bubbles: true, composed: true}));
  }

  dispose(): void {
    for (const i of this.instances) { try { i.dispose?.(); } catch { /* ignore */ } }
    this.instances.clear();
  }

  frame(children: Child, title?: string | null, meta?: string | null, actions = false): HTMLElement {
    // header="none" leaves it out; any other value is the header's text (a dashboard's own words for it)
    const own = this.getAttribute("header");
    if (own && own !== "none") title = own;
    const headless = own === "none" || !title;
    // actions="view save" (drawn widgets only): in the header, else floating in a corner
    const buttons = actions ? tools(this, headless) : null;
    const head = headless ? null
      : el("div", {class: "head", part: "head"}, el("h2", {text: title}),
        meta || buttons ? el("div", {class: "head-end"}, meta ? el("span", {class: "meta", text: meta}) : null, buttons) : null);
    return el("div", {class: "frame", part: "frame"}, head, children, headless ? buttons : null);
  }

  /** loading | ready | empty | error: on the element as data-state (and :state(...)) for the page's CSS. */
  setState(state: "loading" | "ready" | "empty" | "error"): void {
    if (this.dataset.state !== state) this.dataset.state = state;
    try {
      for (const s of ["loading", "ready", "empty", "error"]) {
        if (s === state) this.internals?.states?.add(s); else this.internals?.states?.delete(s);
      }
    } catch { /* CustomStateSet not supported: data-state is enough */ }
  }

  skeleton(): void {
    this.setState("loading");
    this.dispose();
    this.root.replaceChildren(this.frame(el("div", {class: "skeleton", "aria-busy": "true"},
      el("div", {class: "bar", style: "width:40%"}), el("div", {class: "bar", style: "height:64px"}),
      el("div", {class: "bar", style: "width:70%"})), null));
  }

  fail(err: ApiError, status?: number): void {
    this.dispose();
    this.layout = null;
    this.setState("error");
    // The page decides first: preventDefault() on pg-widget:error (or errors="hide") and the widget draws
    // nothing, so the page can show its own message, hide the widget, or retry.
    const detail = {code: err.code, message: err.message, error_id: err.error_id, status, source: err.source};
    const drawOwn = this.dispatchEvent(new CustomEvent("pg-widget:error", {detail, bubbles: true, composed: true,
      cancelable: true}));
    const setup = SETUP_CODES[err.code || ""];
    if (setup) {
      const note = `pg-widget ${this.getAttribute("name")}: ${err.code}: ${err.message}${setup.hint ? ` (${setup.hint})` : ""}`;
      if (!WARNED.has(note)) { WARNED.add(note); console.warn(note); }
    }
    if (!drawOwn || this.getAttribute("errors") === "hide") { this.root.replaceChildren(); return; }
    const unavailable = err.code === "source_unavailable";
    const message = unavailable
      ? `Data source ${err.source ? `"${err.source}"` : ""} isn't available right now.`
      : setup ? `${setup.title}: ${err.message || err.code}` : err.message || "Something went wrong.";
    this.root.replaceChildren(this.frame(el("div", {class: `notice ${unavailable ? "" : "error"}`, role: "status"},
      el("div", {class: "icon", text: unavailable ? "i" : "!"}),
      el("div", {}, el("div", {class: "msg", text: message}),
        err.error_id ? el("div", {class: "id", text: `error ${err.error_id}`}) : null,
        err.traceback ? el("pre", {text: err.traceback}) : null)), this.getAttribute("name")));
  }

  render(layout: Render): void {
    this.dispose();
    this.layout = layout;
    this.setState(layout.empty ? "empty" : "ready");
    const ctx: BlockCtx = {
      dark: () => !!this._dark, palette: () => palette(this), host: this, fmt, layout,
      // For the map's tile requests to this server (the tenant tile gateway): synchronous, so the current token.
      auth: (url) => (url.startsWith(`${BASE}/api/v1/tiles/`)
        ? {"X-Embed-Key": this.getAttribute("embed-key") || DEFAULT_KEY, ...(TOKEN.value ? {Authorization: `Bearer ${TOKEN.value}`} : {})}
        : null),
      add: (inst) => { this.instances.add(inst); },
      select: (block: Block, row, index, params) => {
        this.pgSelection = {block: block.type, title: block.title, row, index, params: params || null};
        this.emit("select", this.pgSelection);
      },
      lazy: (box, start) => queueMicrotask(() => { start().catch((e) => {
        box.replaceChildren(el("div", {class: "notice error"}, el("div", {class: "icon", text: "!"}),
          el("div", {class: "msg", text: `Couldn't draw this block: ${(e as Error).message || e}`})));
      }); }),
    };
    const grid = el("div", {class: "grid", style: `--cols:${Math.max(1, Math.min(3, layout.columns || 2))}`});
    for (const b of layout.blocks || []) {
      const span = b.span === "full" ? "span-full" : (b.span || 0) > 1 ? `span-${b.span}` : "";
      grid.append(el("section", {class: `block block-${b.type} ${span}`, part: `block block-${b.type}`},
        b.title ? el("h3", {text: b.title}) : null, renderBlock(b, ctx)));
    }
    const warnings = layout.warnings || [];
    const warn = warnings.length ? el("div", {class: "warn", text: warnings.join(" · ")}) : null;
    this.root.replaceChildren(this.frame([grid, warn], layout.title, layout.ref && layout.ref !== "main" ? `preview: ${layout.ref}` : null,
      true));
    this.root.classList.toggle("narrow", this.clientWidth < 520);
  }

  /** Re-fetch now (e.g. after changing params programmatically). */
  refresh(): void { this.layout = null; void this.load(); }

  /** Switch tenant: a new token (or token URL), then every widget on the page renders again. */
  static async setToken(token: string): Promise<void> {
    TOKEN.url = TOKEN.provider = null; TOKEN.value = token; TOKEN.exp = tokenClaims(token).exp || 0; PgWidget.refreshAll();
  }
  static async setTokenUrl(url: string): Promise<void> {
    TOKEN.provider = null; TOKEN.url = url; TOKEN.value = null; TOKEN.exp = 0; await tenantToken(true); PgWidget.refreshAll();
  }
  /** For apps whose token endpoint needs more than cookies (a bearer header, a CSRF token): an async function
   * returning {token, expires_at} (or the token). Called now and before each token expires. */
  static async setTokenProvider(fn: TokenProvider): Promise<void> {
    TOKEN.url = null; TOKEN.provider = fn; TOKEN.value = null; TOKEN.exp = 0; await tenantToken(true); PgWidget.refreshAll();
  }
  static token(): string | null { return TOKEN.value; }
  /** Forget the tenant token (the user signed out): widgets render again and show "needs a tenant token"
   *  until a new token, token URL or provider is set. */
  static signOut(): void { TOKEN.url = TOKEN.provider = null; TOKEN.value = null; TOKEN.exp = 0; PgWidget.refreshAll(); }
  /** The current tenant token, fetched from the page's token URL if there is none yet (no re-render). */
  static ensureToken(): Promise<string | null> { return tenantToken(); }
  static refreshAll(): void {
    META.clear();
    document.querySelectorAll<PgWidget>("pg-widget").forEach((w) => w.refresh());
    document.querySelectorAll<HTMLElement & { refresh(): void }>("pg-dashboard").forEach((d) => d.refresh());
  }
}
