// @ts-nocheck -- moved from static/*.js as it was (step 1 of docs/web-plan.md); typed module by module next
/*
 * <pg-widget> and <pg-dashboard>: Vetinari widgets and dashboards in any web page.
 *
 *   <script type="module" src="https://widgets.<domain>/embed.js?key=pgw_..."></script>
 *   <pg-widget name="station-card" station-id="42" theme="auto"></pg-widget>
 *
 * Every attribute except the reserved ones below is a widget parameter
 * (station-id -> station_id); change one and the widget re-renders. Or pass them
 * all at once: params='{"station_id": "42"}'.
 *
 * Reserved: name, theme (auto | light | dark | class), embed-key, api, ref,
 * params, loading (lazy), header (none), follow, fill (take the element's height), map-controls
 * (top-left|top-right|bottom-left|bottom-right), data-layout. A widget with the
 * `hidden` attribute doesn't fetch until it is shown.
 *   theme="auto"   dark when <html> has class "dark" or data-theme="dark",
 *                  light for "light", else the OS setting
 *   theme="class"  dark exactly when <html> has class "dark" (Tailwind)
 *
 * Tenants: a page that shows a customer (tenant) their own data gets a tenant
 * token and every widget, lookup and map tile is scoped to that tenant:
 *   <script type="module" src=".../embed.js?key=pgw_..." data-token-url="/widget-token"></script>
 *     the host's own backend answers {token, expires_at} for its signed-in user
 *     (it gets them from POST /api/v1/tenant-token); refreshed before expiry
 *   <script ... data-token="...">   a token issued for a page without a backend
 *   customElements.get("pg-widget").setTokenUrl(url) / .setToken(token) / .setTokenProvider(async fn)
 *     switch tenant (or token source) and re-render; fetched tokens are refreshed a minute before they
 *     expire, when the tab is shown again, and on a 401 token_expired (retried once). Each new token
 *     fires a pg-widget:token event on document.
 *
 * Styling: CSS custom properties on the element or any ancestor, e.g.
 *   pg-widget { --pg-font: Inter; --pg-primary: #0a6fae; --pg-radius: 8px; }
 * See the integration docs at https://widgets.<domain>/static/integration.html.
 *
 * Events (bubbling): pg-widget:loaded, pg-widget:error, pg-widget:select, and
 * pg-widget:follow (on a follower, just before it applies a selection).
 *
 * Dashboards: <pg-dashboard name="market-explorer"></pg-dashboard> draws a published dashboard (its widgets,
 * filters as dropdowns (on the canvas, in a drawer or in a bar across the top) and drawers) with the same key
 * and token; device="desktop|tablet|phone" forces a layout (else by
 * width). customElements.get("pg-dashboard").list() gives the dashboards this page may open. Events:
 * pg-dashboard:loaded, :error, :select, :state, :filter.
 *
 * Composition: a click in a widget (a row, a map feature, a drawn area) puts
 * `params` on its pg-widget:select event; a widget with follow="<selector>"
 * takes the ones it accepts as its own parameters (null removes one):
 *   <pg-widget id="picker" name="area-select"></pg-widget>
 *   <pg-widget name="product-breakdown" follow="#picker"></pg-widget>
 */

const SCRIPT = new URL(import.meta.url);
const BASE = SCRIPT.origin;
const DEFAULT_KEY = SCRIPT.searchParams.get("key") || "";
const SCRIPT_EL = [...document.querySelectorAll("script[src]")]
  .find((s) => { try { return new URL(s.src, location.href).href === SCRIPT.href; } catch { return false; } });

// --- tenant tokens --------------------------------------------------------------------------
// Where tokens come from: a URL on the host's own backend (data-token-url, same-origin GET with the user's
// cookies), a function the page sets (setTokenProvider, for apps that authenticate otherwise), or one fixed
// token (data-token, an issued token: never refreshed). Fetched tokens are refreshed a minute before they expire.
const TOKEN = {url: SCRIPT_EL?.dataset.tokenUrl || null, provider: null, value: SCRIPT_EL?.dataset.token || null,
  exp: 0, pending: null};
const refreshable = () => !!(TOKEN.url || TOKEN.provider);

function tokenClaims(t) {
  try { return JSON.parse(atob(t.split(".")[0].replace(/-/g, "+").replace(/_/g, "/"))); } catch { return {}; }
}

async function tenantToken(force = false) {
  if (!refreshable()) return TOKEN.value;
  const now = Date.now() / 1000;
  if (!force && TOKEN.value && TOKEN.exp - now > 60) return TOKEN.value;
  if (!TOKEN.pending) {
    const fetched = TOKEN.provider ? Promise.resolve().then(() => TOKEN.provider())
      : fetch(TOKEN.url, {credentials: "same-origin", cache: "no-store"})
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`the page's token URL answered HTTP ${r.status}`))));
    TOKEN.pending = fetched
      .then((t) => {
        if (typeof t === "string") t = {token: t};
        if (!t || !t.token) throw new Error("the page's token source gave no token");
        TOKEN.value = t.token;
        TOKEN.exp = t.expires_at || tokenClaims(t.token).exp || now + 300;
        document.dispatchEvent(new CustomEvent("pg-widget:token", {detail: {expires_at: TOKEN.exp}}));
        return t.token;
      })
      .finally(() => { TOKEN.pending = null; });
  }
  return TOKEN.pending;
}

/** Fetch from the widget API with the embed key's page and, for tenant pages, the tenant token. */
async function apiFetch(url, init = {}, retried = false) {
  const token = await tenantToken();
  const headers = {...(init.headers || {}), ...(token ? {Authorization: `Bearer ${token}`} : {})};
  const res = await fetch(url, {...init, headers, mode: "cors",
    credentials: url.origin === location.origin ? "same-origin" : "omit"});
  if (res.status === 401 && refreshable() && !retried) {
    const body = await res.clone().json().catch(() => ({}));
    if (body.code === "token_expired" || body.code === "bad_token") { await tenantToken(true); return apiFetch(url, init, true); }
  }
  return res;
}

// Keep a fetched token fresh in the background, so maps (whose tile requests can't wait) always have one.
// Background tabs throttle timers, so also refresh when the tab is shown again (a map's next tiles need it).
setInterval(() => { if (refreshable() && TOKEN.value) tenantToken().catch(() => {}); }, 30_000);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && refreshable() && TOKEN.value) tenantToken().catch(() => {});
});
// What a page says its theme is ("dark", "light" or null), from the markers sites and tools put on <html> or
// <body>: class dark / light (Tailwind, marimo's body), data-theme (marimo, many sites), and JupyterLab's
// data-jp-theme-light. A page that only adds and removes "dark" says nothing when light (see theme="class").
const THEME_ATTRS = ["class", "data-theme", "data-jp-theme-light"];
function pageTheme(doc) {
  for (const el of [doc.documentElement, doc.body]) {
    if (!el) continue;
    const t = (el.dataset.theme || "").toLowerCase();
    if (el.classList.contains("dark") || t === "dark") return "dark";
    if (el.classList.contains("light") || t === "light") return "light";
    if (el.dataset.jpThemeLight === "true") return "light";
    if (el.dataset.jpThemeLight === "false") return "dark";
  }
  return null;
}
// The pages whose theme a widget follows: its own and, in a same-origin iframe (a notebook's output), the
// page around it.
function themeDocs() {
  const docs = [document];
  try { if (window.parent !== window && window.parent.document) docs.push(window.parent.document); } catch (e) { /* another origin */ }
  return docs;
}

// Codes that mean the page isn't set up for this widget: shown as such, and explained once in the console.
const SETUP_CODES = {
  bad_key: {title: "Unknown embed key", hint: "check the key in embed.js?key=…"},
  forbidden_origin: {title: "Not allowed on this site", hint: "an admin adds this page's origin: task ctl -- add-embed <name> --origin <origin>"},
  widget_not_allowed: {title: "Not allowed for this embed key", hint: "an admin adds it: task ctl -- add-embed <name> --widget <widget>"},
  unknown_widget: {title: "No such widget", hint: "check the name attribute; the gallery lists them"},
  widget_not_granted: {title: "Not available for this customer", hint: "the tenant isn't granted this widget"},
  token_required: {title: "Needs a tenant token", hint: "add data-token-url to the script tag, or call PgWidget.setTokenProvider"},
  token_unavailable: {title: "No tenant token", hint: "the page's token URL or provider failed; pg-widget:token-error says why"},
  token_expired: {title: "Tenant token expired", hint: null},
  bad_token: {title: "Tenant token not valid", hint: null},
};
const WARNED = new Set();
let tokenErrorSent = 0;
/** A failed token fetch, once per few seconds for the whole page: the app can sign the user in again. */
function tokenError(e) {
  if (Date.now() - tokenErrorSent < 5000) return;
  tokenErrorSent = Date.now();
  document.dispatchEvent(new CustomEvent("pg-widget:token-error", {detail: {message: String(e.message || e)}}));
}

const RESERVED = new Set(["name", "theme", "embed-key", "api", "ref", "params", "loading", "header", "follow",
  "class", "style", "id", "slot", "hidden", "title", "lang", "dir", "tabindex", "part", "is",
  // what frameworks put on custom elements (React 18 writes className as "classname")
  "classname", "htmlfor", "key", "frameless", "fill", "map-controls", "empty", "errors"]);
// (playground_helpers.widgets._widget.HOST_ATTRIBUTES mirrors this list: a test compares them.)

const CSS = `
*, *::before, *::after { box-sizing: border-box; }
:host { display: block; position: relative; min-width: 0;
  --_font: var(--pg-font, var(--font-family-base, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif));
  --_primary: var(--pg-primary, var(--color-cprimary-500, #007BC2));
  --_accent: var(--pg-accent, var(--color-cprimary, #1EAFFB));
  --_secondary: var(--pg-secondary, var(--color-csecondary, #03DAC5));
  --_midnight: var(--pg-midnight, #002347);
  --_radius: var(--pg-radius, 10px);
  --_gap: var(--pg-gap, 12px);
  --_success: var(--pg-success, var(--color-success, #22c55e));
  --_danger: var(--pg-danger, var(--color-danger, #ef4444));
}
:host([hidden]) { display: none; }
/* empty="hide": nothing to show, so take no space (data-state="empty" says so to the page's own CSS too) */
:host([empty="hide"][data-state="empty"]) { display: none; }
.pg { font-family: var(--_font); font-size: 14px; line-height: 1.45; color: var(--_ink);
  -webkit-font-smoothing: antialiased;
  --_surface: var(--pg-surface, var(--color-surface, #ffffff));
  --_surface-2: var(--pg-surface-alt, var(--color-surface-alt, #fafafa));
  --_ink: var(--pg-ink, var(--color-on-surface-strong, #171717));
  --_muted: var(--pg-muted, var(--color-on-surface, #525252));
  --_line: var(--pg-line, var(--color-outline, #e5e5e5));
  /* good and bad news (deltas, sparklines, badges): the theme's success and danger, readable as text */
  --_good: color-mix(in srgb, var(--_success) 75%, var(--_ink));
  --_bad: color-mix(in srgb, var(--_danger) 85%, var(--_ink));
}
.pg.dark {
  --_surface: var(--pg-surface-dark, var(--color-surface-dark, #121212));
  --_surface-2: var(--pg-surface-alt-dark, var(--color-surface-dark-alt, #171717));
  --_ink: var(--pg-ink-dark, var(--color-on-surface-dark-strong, #ffffff));
  --_muted: var(--pg-muted-dark, var(--color-on-surface-dark, #a3a3a3));
  --_line: var(--pg-line-dark, var(--color-outline-dark, #333333));
}
.frame { background: var(--_surface); border: 1px solid var(--_line); border-radius: var(--_radius);
  padding: calc(var(--_gap) + 2px); }
:host([frameless]) .frame { background: transparent; border: 0; padding: 0; }
/* fill: the widget takes its element's height (the host sizes it, e.g. a full-screen map); a map block stretches. */
:host([fill]) { display: block; height: 100%; }
/* In a dashboard cell of a set height: the card is the cell's size, so the cards of a row end level, and content
   taller than the cell (a narrower screen wraps text) scrolls inside the card instead of running under the next. */
:host([stretch]) { height: 100%; }
:host([stretch]) .pg { height: 100%; }
:host([stretch]) .frame { height: 100%; box-sizing: border-box; overflow: auto; scrollbar-width: thin;
  scrollbar-color: transparent transparent; }
:host([stretch]:hover) .frame { scrollbar-color: color-mix(in srgb, var(--_muted) 45%, transparent) transparent; }
:host([fill]) .pg, :host([fill]) .frame { height: 100%; }
:host([fill]) .frame { display: flex; flex-direction: column; box-sizing: border-box; }
:host([fill]) .grid { flex: 1 1 auto; min-height: 0; grid-auto-rows: minmax(0, 1fr); }
:host([fill]) .block-map { display: flex; flex-direction: column; min-height: 0; }
:host([fill]) .block-map .map { flex: 1 1 auto; height: auto !important; min-height: 200px; }
:host([fill][frameless]) .block-map { padding: 0; border: 0; border-radius: 0; background: transparent; }
.head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; margin: 0 0 var(--_gap); }
.head h2 { font-size: 15px; font-weight: 700; margin: 0; color: var(--_ink); letter-spacing: -0.01em; }
.head .meta { font-size: 11px; color: var(--_muted); white-space: nowrap; }
.grid { display: grid; gap: var(--_gap); grid-template-columns: repeat(var(--cols, 2), minmax(0, 1fr)); }
.narrow .grid { grid-template-columns: minmax(0, 1fr); }
.block { min-width: 0; background: var(--_surface-2); border: 1px solid var(--_line); border-radius: calc(var(--_radius) - 2px);
  padding: 12px; }
.block-kpi, .block-text { background: transparent; border: 0; padding: 0; }
.block.span-2 { grid-column: span 2; } .block.span-3 { grid-column: span 3; } .block.span-full { grid-column: 1 / -1; }
.narrow .block { grid-column: auto !important; }
.block h3 { font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .04em; color: var(--_muted);
  margin: 0 0 8px; }
.kpis { display: grid; gap: var(--_gap); grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); }
/* Even rows: 4 tiles as 4 or 2+2, 6 as 6, 3+3 or 2+2+2 (never 3+1 or 5+1), by the room the block has. */
.block-kpi { container-type: inline-size; }
.kpis.n4 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.kpis.n6 { grid-template-columns: repeat(6, minmax(0, 1fr)); }
@container (max-width: 560px) { .kpis.n4 { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@container (max-width: 860px) { .kpis.n6 { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@container (max-width: 440px) { .kpis.n6 { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.kpi-item { background: var(--_surface-2); border: 1px solid var(--_line); border-radius: calc(var(--_radius) - 2px);
  padding: 10px 12px; min-width: 0; border-left: 3px solid var(--_primary); }
.kpi-label { font-size: 12px; color: var(--_muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kpi-item { container-type: inline-size; }
/* A finding: what to take from the block it sits with, in a few words, larger than the text around it. */
.md.finding { font-size: 15px; font-weight: 600; line-height: 1.35; color: var(--_ink); letter-spacing: -0.005em; }
.md.finding strong { color: var(--_primary); }
/* A figure never breaks ("ZAR 175.6 / M"): it shrinks with its tile instead. */
.kpi-value { font-size: clamp(15px, 15cqi, 22px); font-weight: 700; color: var(--_ink); letter-spacing: -0.02em;
  line-height: 1.2; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kpi-value.words { font-size: 17px; letter-spacing: -0.01em; line-height: 1.3; hyphens: auto; white-space: normal; }
.kpi-caption { font-size: 12px; color: var(--_muted); margin-top: 2px; }
.delta { font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
.delta.good, .spark.good { color: var(--_good); } .delta.bad, .spark.bad { color: var(--_bad); }
.delta.flat, .spark.flat { color: var(--_muted); }
.spark { display: block; width: 100%; height: 28px; margin-top: 6px; overflow: visible; color: var(--_primary); }
.spark .l { fill: none; stroke: currentColor; stroke-width: 1.6; vector-effect: non-scaling-stroke; stroke-linejoin: round; }
.spark .a { fill: currentColor; opacity: .12; stroke: none; } .spark circle { fill: currentColor; }
.block-text p { margin: 0 0 8px; color: var(--_ink); } .block-text p:last-child { margin-bottom: 0; }
.block-text ul { margin: 0 0 8px; padding-left: 18px; } .block-text code { font-size: 12px; background: var(--_surface-2);
  border: 1px solid var(--_line); border-radius: 4px; padding: 0 4px; }
a { color: var(--_primary); }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th { text-align: left; font-weight: 600; color: var(--_muted); font-size: 12px; padding: 6px 8px;
  border-bottom: 1px solid var(--_line); white-space: nowrap; }
td { padding: 6px 8px; border-bottom: 1px solid var(--_line); color: var(--_ink); vertical-align: top; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
tbody tr { cursor: pointer; } tbody tr:hover td { background: color-mix(in srgb, var(--_primary) 8%, transparent); }
.table-wrap { overflow-x: auto; }
.pager { display: flex; justify-content: flex-end; align-items: center; gap: 6px; margin-top: 8px; font-size: 12px;
  color: var(--_muted); }
button { font: inherit; font-size: 12px; color: var(--_ink); background: var(--_surface); border: 1px solid var(--_line);
  border-radius: 6px; padding: 2px 8px; cursor: pointer; }
button:disabled { opacity: .4; cursor: default; }
.list { list-style: none; margin: 0; padding: 0; }
.list li { display: flex; align-items: center; gap: 10px; padding: 7px 2px; border-bottom: 1px solid var(--_line);
  cursor: pointer; } .list li:last-child { border-bottom: 0; }
/* A label gets two lines before it is cut short (an action, "Add Bread & bakery at 54 locations", on a phone). */
.list .l { flex: 1; min-width: 0; } .list .t { color: var(--_ink); font-weight: 600; overflow: hidden;
  display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow-wrap: anywhere; } .list .s { color: var(--_muted); font-size: 12px; }
.list .v { font-weight: 700; font-variant-numeric: tabular-nums; }
.badge { font-size: 11px; font-weight: 600; border-radius: 999px; padding: 1px 8px;
  background: color-mix(in srgb, var(--_primary) 15%, transparent); color: var(--_primary); white-space: nowrap; }
.badge.good { background: color-mix(in srgb, var(--_good) 15%, transparent); color: var(--_good); }
.badge.bad { background: color-mix(in srgb, var(--_bad) 15%, transparent); color: var(--_bad); }
.list .dot { width: 10px; height: 10px; border-radius: 3px; flex: none; }
.list .bar { height: 5px; border-radius: 3px; background: color-mix(in srgb, var(--_line) 70%, transparent); margin-top: 5px;
  overflow: hidden; } .list .bar span { display: block; height: 100%; border-radius: 3px; background: var(--_primary);
  transition: width .4s ease; }
.chart, .map { width: 100%; }
.map { border-radius: calc(var(--_radius) - 4px); overflow: hidden; }
.skeleton .bar { height: 14px; border-radius: 6px; background: var(--_surface-2); margin: 10px 0; overflow: hidden;
  position: relative; }
.skeleton .bar::after { content: ""; position: absolute; inset: 0; transform: translateX(-100%);
  background: linear-gradient(90deg, transparent, color-mix(in srgb, var(--_line) 70%, transparent), transparent);
  animation: shimmer 1.2s infinite; }
@keyframes shimmer { to { transform: translateX(100%); } }
.notice { display: flex; gap: 10px; align-items: flex-start; color: var(--_ink); }
.notice .icon { width: 28px; height: 28px; flex: none; border-radius: 50%; display: grid; place-items: center;
  font-weight: 700; background: color-mix(in srgb, var(--_primary) 15%, transparent); color: var(--_primary); }
.notice.error .icon { background: color-mix(in srgb, var(--_danger) 15%, transparent); color: var(--_danger); }
.notice .msg { font-size: 13px; } .notice .id { font-size: 11px; color: var(--_muted); margin-top: 2px; }
.notice pre { white-space: pre-wrap; font-size: 11px; max-height: 240px; overflow: auto; color: var(--_muted); }
.warn { font-size: 11px; color: var(--_muted); margin-top: 8px; }
/* Map popups, in the widget's own colours. ".pg" first: MapLibre's stylesheet is adopted after this one, and its
   white popup would otherwise win (dark text on white in light mode, white on white in dark). */
.pg .maplibregl-popup-content { font: 12px/1.4 var(--_font); color: var(--_ink); background: var(--_surface);
  border: 1px solid var(--_line); border-radius: calc(var(--_radius) - 2px); padding: 10px 12px;
  box-shadow: 0 8px 24px rgba(0,0,0,.28); }
.pg .maplibregl-popup-content .pop-title { font-size: 13px; font-weight: 700; margin: 0 0 4px; color: var(--_ink); }
.pg .maplibregl-popup-content dl { display: grid; grid-template-columns: auto 1fr; gap: 2px 10px; margin: 0; }
.pg .maplibregl-popup-content dt { color: var(--_muted); }
.pg .maplibregl-popup-content dd { margin: 0; font-weight: 600; }
.pg .maplibregl-popup-close-button { color: var(--_muted); }
.pg .maplibregl-popup-anchor-bottom .maplibregl-popup-tip, .pg .maplibregl-popup-anchor-bottom-left .maplibregl-popup-tip,
  .pg .maplibregl-popup-anchor-bottom-right .maplibregl-popup-tip { border-top-color: var(--_surface); }
.pg .maplibregl-popup-anchor-top .maplibregl-popup-tip, .pg .maplibregl-popup-anchor-top-left .maplibregl-popup-tip,
  .pg .maplibregl-popup-anchor-top-right .maplibregl-popup-tip { border-bottom-color: var(--_surface); }
.pg .maplibregl-popup-anchor-left .maplibregl-popup-tip { border-right-color: var(--_surface); }
.pg .maplibregl-popup-anchor-right .maplibregl-popup-tip { border-left-color: var(--_surface); }
.carousel .stage { position: relative; overflow: hidden; border-radius: calc(var(--_radius) - 4px); outline: none;
  background: color-mix(in srgb, var(--_ink) 7%, var(--_surface)); touch-action: pan-y; }
.carousel .stage:focus-visible { box-shadow: 0 0 0 2px var(--_primary); }
.carousel .stage img { display: block; width: 100%; height: 100%; object-fit: var(--fit, cover); cursor: zoom-in;
  transition: opacity .2s; }
.carousel .stage img.loading { opacity: 0; }
.carousel .broken { position: absolute; inset: 0; display: grid; place-items: center; font-size: 13px; color: var(--_muted); }
.carousel .broken[hidden] { display: none; }
.carousel .nav { position: absolute; top: 50%; transform: translateY(-50%); width: 36px; height: 36px; padding: 0;
  border: 0; border-radius: 50%; display: grid; place-items: center; background: rgb(0 0 0 / .45); color: #fff;
  backdrop-filter: blur(4px); transition: background .15s; }
.carousel .nav:hover { background: rgb(0 0 0 / .65); }
.carousel .nav svg { width: 18px; height: 18px; }
.carousel .nav.prev { left: 10px; } .carousel .nav.next { right: 10px; }
.carousel .count { position: absolute; right: 10px; bottom: 10px; font-size: 11px; font-weight: 600; color: #fff;
  background: rgb(0 0 0 / .55); border-radius: 999px; padding: 2px 9px; font-variant-numeric: tabular-nums; }
.carousel .cap { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin-top: 8px;
  font-size: 13px; font-weight: 600; color: var(--_ink); min-height: 1.45em; }
.carousel .cap a { font-size: 12px; font-weight: 500; white-space: nowrap; text-decoration: none; }
.carousel .thumbs { position: relative; display: flex; gap: 6px; overflow-x: auto; margin-top: 8px; padding: 2px; scrollbar-width: thin; }
.carousel .thumbs button { flex: none; width: 68px; height: 50px; padding: 0; overflow: hidden; border-radius: 6px;
  border: 2px solid transparent; background: var(--_surface); opacity: .65; transition: opacity .15s; }
.carousel .thumbs button:hover { opacity: .9; }
.carousel .thumbs button.on { border-color: var(--_primary); opacity: 1; }
.carousel .thumbs img { display: block; width: 100%; height: 100%; object-fit: cover; }
.carousel .thumbs img.gone { visibility: hidden; }
.carousel .thumbs button { background: color-mix(in srgb, var(--_ink) 7%, var(--_surface)); }
/* map actions toolbar */
.pg-toolbar { position: absolute; top: 8px; left: 50%; transform: translateX(-50%); z-index: 3; display: flex; align-items: center;
  gap: 8px; padding: 6px 10px; border-radius: 12px; border: 1px solid rgba(212, 212, 212, .7); background: rgba(163, 163, 163, .85);
  color: #404040; box-shadow: 0 12px 32px rgba(0, 0, 0, .20); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px);
  max-width: calc(100% - 2rem); }
.pg-tool-group { display: flex; align-items: center; gap: 4px; }
.pg-tool-group + .pg-tool-group { border-left: 1px solid rgba(212, 212, 212, .7); padding-left: 8px; }
.pg-toolbar button { position: relative; display: grid; place-items: center; border: 0; border-radius: 8px; padding: 8px 12px;
  background: rgba(255, 255, 255, .85); color: #404040; cursor: pointer; transition: background .2s, color .2s, box-shadow .2s; }
.pg-toolbar button svg { width: 20px; height: 20px; }
/* A drawer over the map (a dashboard's overlay drawer): its controls, toolbar and credits stay in the part showing. */
.pg .maplibregl-ctrl-top-right, .pg .maplibregl-ctrl-bottom-right { right: var(--pg-inset-right, 0px); transition: right .2s; }
.pg .maplibregl-ctrl-top-left, .pg .maplibregl-ctrl-bottom-left { left: var(--pg-inset-left, 0px); transition: left .2s; }
.pg .maplibregl-ctrl-bottom-left, .pg .maplibregl-ctrl-bottom-right { bottom: var(--pg-inset-bottom, 0px); }

.pg-toolbar button::after { content: ""; position: absolute; left: 12px; right: 12px; bottom: 4px; height: 2px; border-radius: 999px;
  background: var(--_accent); transform: scaleX(0); transition: transform .2s; }
.pg-toolbar button:hover { background: rgba(0, 0, 0, .05); color: #171717; box-shadow: 0 0 6px rgba(0, 0, 0, .08); }
.pg-toolbar button:hover::after, .pg-toolbar button:focus-visible::after, .pg-toolbar button.active::after { transform: scaleX(1); }
.pg-toolbar button:focus-visible { outline: none; box-shadow: 0 0 0 1px rgba(115, 115, 115, .6); background: rgba(0, 0, 0, .1); }
.pg-toolbar button.active { background: rgba(0, 0, 0, .05); color: var(--_accent); filter: drop-shadow(0 0 8px rgba(0, 0, 0, .10)); }
.dark .pg-toolbar { border: 0; background: rgba(0, 0, 0, .6); color: #a3a3a3; box-shadow: 0 12px 32px rgba(0, 0, 0, .35); }
.dark .pg-toolbar button { background: transparent; color: #a3a3a3; }
.dark .pg-toolbar button::after { background: #fff; }
.dark .pg-toolbar button:hover { background: rgba(255, 255, 255, .08); color: #f5f5f5; box-shadow: 0 0 6px rgba(255, 255, 255, .05); }
.dark .pg-toolbar button.active { background: rgba(255, 255, 255, .05); color: #fff; }
.dark .pg-tool-group + .pg-tool-group { border-left-color: rgba(82, 82, 82, .5); }
.pg-toolbar-hint { position: absolute; top: 62px; left: 50%; transform: translateX(-50%); z-index: 3; font: 600 12px var(--_font);
  color: #fff; background: rgba(0, 0, 0, .62); border-radius: 999px; padding: 4px 12px; white-space: nowrap; pointer-events: none; }
@media (prefers-reduced-motion: reduce) { .pg-toolbar button, .pg-toolbar button::after { transition: none; } }
/* A narrow map (a phone; the map is the container "pgmap"): fingers pinch and drag, so the zoom and full-screen
   buttons go; the map actions are a small column in the top-right corner, clear of the key (top left). */
@container pgmap (max-width: 560px) {
  .maplibregl-ctrl-group { display: none; }
  .pg-toolbar { top: 8px; right: 8px; left: auto; transform: none; flex-direction: column; gap: 4px; padding: 4px;
    border-radius: 10px; max-width: none; }
  .pg-tool-group { flex-direction: column; gap: 4px; }
  .pg-tool-group + .pg-tool-group { border-left: 0; padding-left: 0; border-top: 1px solid rgba(212, 212, 212, .7); padding-top: 4px; }
  .dark .pg-tool-group + .pg-tool-group { border-top-color: rgba(82, 82, 82, .5); }
  .pg-toolbar button { padding: 7px; }
  .pg-toolbar button svg { width: 18px; height: 18px; }
  .pg-toolbar button::after { left: 6px; right: 6px; bottom: 3px; }
  .pg-toolbar-hint { top: auto; bottom: 12px; }
}
`;

let SHEET = null;
const META = new Map();   // widget metadata URL -> Promise<Set of param names>
function sheet() {
  if (!SHEET) { SHEET = new CSSStyleSheet(); SHEET.replaceSync(CSS); }
  return SHEET;
}

// --- formatting -----------------------------------------------------------------------

export function fmt(value, format) {
  if (value === null || value === undefined || value === "") return "—";
  const [kind, arg, style] = String(format || "").split(":");
  const compact = style === "compact" || kind === "compact" ? {notation: "compact", maximumFractionDigits: 1} : null;
  try {
    if (kind === "date" || kind === "datetime") {
      const d = new Date(value);
      if (isNaN(d)) return String(value);
      return kind === "date" ? d.toLocaleDateString(undefined, {year: "numeric", month: "short", day: "numeric"})
                             : d.toLocaleString(undefined, {dateStyle: "medium", timeStyle: "short"});
    }
    if (typeof value === "boolean") return value ? "Yes" : "No";
    if (typeof value !== "number") return String(value);
    if (kind === "int") return new Intl.NumberFormat(undefined, {maximumFractionDigits: 0}).format(value);
    if (kind === "decimal") return new Intl.NumberFormat(undefined, {minimumFractionDigits: +arg || 0,
      maximumFractionDigits: +arg || 0}).format(value);
    if (kind === "percent") return new Intl.NumberFormat(undefined, {style: "percent",
      maximumFractionDigits: +arg || 0}).format(value);
    // currency:<ISO code>; without a code there is no currency to assume: a plain whole number.
    if (kind === "currency") return new Intl.NumberFormat(undefined, arg ? {style: "currency", currency: arg,
      maximumFractionDigits: 0, ...compact} : {maximumFractionDigits: 0, ...compact}).format(value);
    if (kind === "compact") return new Intl.NumberFormat(undefined, compact).format(value);
    return new Intl.NumberFormat(undefined, {maximumFractionDigits: Math.abs(value) < 10 ? 2 : 1}).format(value);
  } catch (e) {
    return String(value);
  }
}

function el(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") n.className = v; else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v);
  }
  for (const c of children.flat()) if (c !== null && c !== undefined) n.append(c instanceof Node ? c : String(c));
  return n;
}

// A small, safe markdown subset: paragraphs, - lists, **bold**, *italic*, `code`, [text](https://...).
function inline(text) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\))/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    if (t.startsWith("**")) out.push(el("strong", {text: t.slice(2, -2)}));
    else if (t.startsWith("`")) out.push(el("code", {text: t.slice(1, -1)}));
    else if (t.startsWith("[")) {
      const [, label, href] = t.match(/^\[([^\]]+)\]\(([^)\s]+)\)$/);
      out.push(/^https:\/\//.test(href) ? el("a", {href, target: "_blank", rel: "noopener noreferrer", text: label})
                                        : label);
    } else out.push(el("em", {text: t.slice(1, -1)}));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function markdown(md) {
  const frag = document.createDocumentFragment();
  for (const para of String(md || "").split(/\n\s*\n/)) {
    const lines = para.split("\n").filter((l) => l.trim());
    if (!lines.length) continue;
    if (lines.every((l) => /^\s*[-*] /.test(l))) {
      frag.append(el("ul", {}, lines.map((l) => el("li", {}, inline(l.replace(/^\s*[-*] /, ""))))));
    } else frag.append(el("p", {}, inline(lines.join(" "))));
  }
  return frag;
}

// --- blocks ------------------------------------------------------------------------------

// A sparkline: the figure's recent history, its last point marked; coloured by how the trend reads.
/** A sparkline. Its colour is the tile's delta's (`tone`), so the line and the arrow never disagree; without a
 *  delta, its first value against its last. */
function spark(values, good, toneOf = null) {
  const ns = "http://www.w3.org/2000/svg";
  const v = values.map((x) => (typeof x === "number" && isFinite(x) ? x : null));
  const nums = v.filter((x) => x !== null);
  if (nums.length < 2) return null;
  const lo = Math.min(...nums), hi = Math.max(...nums), W = 120, H = 28;
  const x = (k) => (k / (v.length - 1)) * W, y = (n) => H - 3 - (hi > lo ? ((n - lo) / (hi - lo)) * (H - 6) : (H - 6) / 2);
  const pts = v.map((n, k) => (n === null ? null : [x(k), y(n)])).filter(Boolean);
  const first = nums[0], last = nums[nums.length - 1];
  const tone = toneOf || (last === first ? "flat" : (last > first) === (good !== "down") ? "good" : "bad");
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("class", `spark ${tone}`); svg.setAttribute("aria-hidden", "true");
  const line = pts.map((p, k) => `${k ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
  const area = document.createElementNS(ns, "path");
  area.setAttribute("d", `${line}L${pts[pts.length - 1][0].toFixed(1)},${H}L${pts[0][0].toFixed(1)},${H}Z`);
  area.setAttribute("class", "a");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", line); path.setAttribute("class", "l");
  const dot = document.createElementNS(ns, "circle");
  dot.setAttribute("cx", pts[pts.length - 1][0]); dot.setAttribute("cy", pts[pts.length - 1][1]); dot.setAttribute("r", "2.5");
  svg.append(area, path, dot);
  return svg;
}

const RENDER = {
  kpi(b) {
    const toneOf = (i) => (typeof i.delta === "number" && isFinite(i.delta)
      ? (i.delta === 0 ? "flat" : (i.delta > 0) === (i.good !== "down") ? "good" : "bad") : null);
    const delta = (i) => {
      if (!("delta" in i)) return null;
      const d = i.delta;
      if (typeof d !== "number" || !isFinite(d)) return el("span", {class: "delta", text: "—"});
      const tone = d === 0 ? "flat" : (d > 0) === (i.good !== "down") ? "good" : "bad";
      const shown = fmt(Math.abs(d), i.delta_format || "percent:1");
      return el("span", {class: `delta ${tone}`, title: `${d > 0 ? "Up" : d < 0 ? "Down" : "No change"} ${shown}`},
        `${d > 0 ? "▲" : d < 0 ? "▼" : "■"} ${shown}`);
    };
    return el("div", {class: `kpis n${b.items.length}`}, b.items.map((i) => el("div", {class: "kpi-item"},
      el("div", {class: "kpi-label", text: i.label ?? ""}),
      el("div", {class: typeof i.value === "string" && i.value.length > 12 ? "kpi-value words" : "kpi-value",
        text: fmt(i.value, i.format)}),
      (i.caption !== null && i.caption !== undefined) || "delta" in i
        ? el("div", {class: "kpi-caption"}, delta(i), i.caption !== null && i.caption !== undefined ? ` ${i.caption}` : null) : null,
      Array.isArray(i.spark) && i.spark.length > 1 ? spark(i.spark, i.good, toneOf(i)) : null)));
  },
  text(b) {
    return el("div", {class: b.kind === "finding" ? "md finding" : "md"}, markdown(b.markdown));
  },
  empty(b) {
    return el("div", {class: "notice empty", role: "status"}, el("div", {class: "icon", text: "–"}),
      el("div", {class: "msg md"}, markdown(b.message)));   // the same safe markdown as text blocks
  },
  list(b, ctx) {
    const top = b.bar ? Math.max(0, ...b.items.map((i) => Math.abs(typeof i.value === "number" ? i.value : 0))) : 0;
    return el("ul", {class: `list ${b.bar ? "bars" : ""}`}, b.items.map((i, n) => {
      const li = el("li", {onclick: () => ctx.select(b, i, n, i.params)},
        i.color ? el("span", {class: "dot", style: `background:${i.color}`}) : null,
        el("div", {class: "l"}, el("div", {class: "t", text: fmt(i.label)}),
          i.subtitle !== null && i.subtitle !== undefined ? el("div", {class: "s", text: fmt(i.subtitle)}) : null,
          b.bar ? el("div", {class: "bar"}, el("span", {style: `width:${top ? (Math.abs(i.value || 0) / top) * 100 : 0}%;` +
            (i.color ? `background:${i.color}` : "")})) : null),
        i.badge !== null && i.badge !== undefined ? el("span", {class: `badge ${i.tone || ""}`, text: String(i.badge)}) : null,
        i.value !== null && i.value !== undefined ? el("span", {class: "v", text: fmt(i.value, b.format)}) : null);
      return li;
    }));
  },
  table(b, ctx) {
    const wrap = el("div");
    const shown = b.columns.map((c, j) => [c, j]).filter(([c]) => !c.hidden);
    const numeric = b.columns.map((c, j) => b.rows.some((r) => typeof r[j] === "number"));
    const paramsOf = (row) => b.emit ? Object.fromEntries(Object.entries(b.emit).map(([p, col]) => [p, row[col]])) : null;
    let page = 0;
    const size = Math.max(1, b.page_size || 10);
    const pages = Math.max(1, Math.ceil(b.rows.length / size));
    const draw = () => {
      const rows = b.rows.slice(page * size, page * size + size);
      const table = el("table", {},
        el("thead", {}, el("tr", {}, shown.map(([c, j]) => el("th", {class: numeric[j] ? "num" : null, text: c.label})))),
        el("tbody", {}, rows.map((r, n) => {
          const row = Object.fromEntries(b.columns.map((c, j) => [c.key, r[j]]));
          return el("tr", {onclick: () => ctx.select(b, row, page * size + n, paramsOf(row))},
            shown.map(([c, j]) => el("td", {class: numeric[j] ? "num" : null, text: fmt(r[j], c.format)})));
        })));
      const pager = pages > 1 ? el("div", {class: "pager"},
        el("button", {onclick: () => { page--; draw(); }, disabled: page === 0 ? "" : null, text: "‹"}),
        `${page + 1} / ${pages}`,
        el("button", {onclick: () => { page++; draw(); }, disabled: page >= pages - 1 ? "" : null, text: "›"})) : null;
      wrap.replaceChildren(...[el("div", {class: "table-wrap"}, table), pager].filter(Boolean));
    };
    draw();
    return wrap;
  },
  chart(b, ctx) {
    const box = el("div", {class: "chart", style: `height:${b.height || 240}px`});
    ctx.lazy(box, () => import(new URL("/static/js/blocks/chart.js", import.meta.url).href).then((m) => m.mount(box, b, ctx)));
    return box;
  },
  carousel(b, ctx) {
    const items = (b.items || []).filter((i) => /^https:\/\//.test(i.src || ""));
    if (!items.length) return el("div", {class: "s", text: "No images."});
    const chevron = (d) => {
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("fill", "none"); svg.setAttribute("stroke", "currentColor");
      svg.setAttribute("stroke-width", "2.5"); svg.setAttribute("stroke-linecap", "round");
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", d); svg.append(path); return svg;
    };
    const img = el("img", {referrerpolicy: "no-referrer", decoding: "async", draggable: "false"});
    const broken = el("div", {class: "broken", hidden: ""}, "This image couldn't be loaded.");
    const count = el("div", {class: "count"});
    const stage = el("div", {class: "stage", tabindex: "0", role: "region", "aria-roledescription": "carousel",
      "aria-label": b.title || "Images", style: `height:${b.height || 320}px;--fit:${b.fit === "contain" ? "contain" : "cover"}`},
      img, broken);
    const cap = el("div", {class: "cap"});
    const thumbs = items.length > 1 ? el("div", {class: "thumbs"}, items.map((i, n) =>
      el("button", {type: "button", title: i.caption || `Image ${n + 1}`, "aria-label": `Show image ${n + 1}`, onclick: () => show(n)},
        el("img", {src: i.src, alt: "", loading: "lazy", decoding: "async", referrerpolicy: "no-referrer",
          onerror: (e) => e.target.classList.add("gone")})))) : null;
    let at = 0;
    const show = (n) => {
      at = (n + items.length) % items.length;
      const i = items[at];
      broken.hidden = true;
      img.classList.add("loading");
      img.alt = i.caption || `Image ${at + 1} of ${items.length}`;
      img.src = i.src;
      count.textContent = `${at + 1} / ${items.length}`;
      cap.replaceChildren(el("span", {text: i.caption ?? ""}),
        el("a", {href: i.src, target: "_blank", rel: "noopener noreferrer", text: "Full size ↗"}));
      if (thumbs) [...thumbs.children].forEach((t, k) => {
        t.classList.toggle("on", k === at);
        if (k === at) {   // keep it in view by scrolling the strip only, never the host page
          const strip = thumbs, left = t.offsetLeft;   // the strip is the offsetParent
          if (left < strip.scrollLeft) strip.scrollLeft = left;
          else if (left + t.offsetWidth > strip.scrollLeft + strip.clientWidth) strip.scrollLeft = left + t.offsetWidth - strip.clientWidth;
        }
      });
      for (const k of [at + 1, at - 1]) {   // warm the neighbours
        const next = items[(k + items.length) % items.length];
        if (next && next !== i) Object.assign(new Image(), {referrerPolicy: "no-referrer", src: next.src});
      }
    };
    const current = () => img.getAttribute("src") === items[at].src;
    img.addEventListener("load", () => { if (current()) { img.classList.remove("loading"); broken.hidden = true; } });
    img.addEventListener("error", () => { if (current()) { img.classList.remove("loading"); broken.hidden = false; } });
    let swiped = false;
    img.addEventListener("click", () => { if (!swiped) ctx.select(b, items[at], at, items[at].params); });
    if (items.length > 1) {
      stage.append(
        el("button", {type: "button", class: "nav prev", "aria-label": "Previous image", onclick: () => show(at - 1)},
          chevron("M15 6l-6 6 6 6")),
        el("button", {type: "button", class: "nav next", "aria-label": "Next image", onclick: () => show(at + 1)},
          chevron("M9 6l6 6-6 6")),
        count);
      stage.addEventListener("keydown", (e) => {
        if (e.key === "ArrowLeft") { show(at - 1); e.preventDefault(); }
        if (e.key === "ArrowRight") { show(at + 1); e.preventDefault(); }
      });
      let x0 = null;
      stage.addEventListener("pointerdown", (e) => { x0 = e.clientX; swiped = false; });
      stage.addEventListener("pointerup", (e) => {
        if (x0 !== null && Math.abs(e.clientX - x0) > 40) { swiped = true; show(at + (e.clientX < x0 ? 1 : -1)); }
        x0 = null;
      });
    }
    show(0);
    return el("div", {class: "carousel"}, stage, cap, thumbs);
  },
  map(b, ctx) {
    const box = el("div", {class: "map", style: `height:${b.height || 320}px`});
    ctx.lazy(box, () => import(new URL("/static/js/blocks/map.js", import.meta.url).href).then((m) => m.mount(box, b, ctx)));
    return box;
  },
};

// --- the element ----------------------------------------------------------------------------

function snake(attr) { return attr.replace(/-/g, "_"); }

function palette(host) {
  const v = getComputedStyle(host).getPropertyValue("--pg-palette").trim();
  return v ? v.split(",").map((s) => s.trim()).filter(Boolean)
           : ["#007BC2", "#03DAC5", "#1EAFFB", "#F59E0B", "#8B5CF6", "#EF4444", "#10B981", "#002347"];
}

class PgWidget extends HTMLElement {
  constructor() {
    super();
    try { this.internals = this.attachInternals(); } catch (e) { this.internals = null; }
    this.attachShadow({mode: "open"});
    this.shadowRoot.adoptedStyleSheets = [sheet()];
    this.root = el("div", {class: "pg", part: "root"});
    this.shadowRoot.append(this.root);
    this.instances = new Set();
    this.timer = null;
    this.abort = null;
    this.layout = null;
  }

  connectedCallback() {
    this.attrObserver = new MutationObserver((records) => {
      if (records.some((r) => r.attributeName === "theme")) this.applyTheme();
      if (records.some((r) => !["theme", "style", "class", "data-state", "empty", "errors"].includes(r.attributeName)))
        this.schedule();
    });
    this.attrObserver.observe(this, {attributes: true});
    this.htmlObserver = new MutationObserver(() => this.applyTheme());
    for (const doc of themeDocs())
      for (const el of [doc.documentElement, doc.body])
        if (el) this.htmlObserver.observe(el, {attributes: true, attributeFilter: THEME_ATTRS});
    this.media = matchMedia("(prefers-color-scheme: dark)");
    this.onMedia = () => this.applyTheme();
    this.media.addEventListener("change", this.onMedia);
    this.sizeObserver = new ResizeObserver(() => {
      this.root.classList.toggle("narrow", this.clientWidth < 520);
      for (const i of this.instances) i.resize?.();
    });
    this.sizeObserver.observe(this);
    this.onFollowed = (e) => this.followed(e);
    document.addEventListener("pg-widget:select", this.onFollowed);
    this.applyTheme();
    if (this.getAttribute("loading") === "lazy" && "IntersectionObserver" in window) {
      this.visible = new IntersectionObserver((entries) => {
        if (entries.some((e) => e.isIntersecting)) { this.visible.disconnect(); this.visible = null; this.load(); }
      });
      this.visible.observe(this);
      this.skeleton();
    } else this.schedule(0);
  }

  disconnectedCallback() {
    this.attrObserver?.disconnect(); this.htmlObserver?.disconnect(); this.sizeObserver?.disconnect();
    this.visible?.disconnect(); this.media?.removeEventListener("change", this.onMedia);
    document.removeEventListener("pg-widget:select", this.onFollowed);
    this.abort?.abort();
    this.dispose();
  }

  get dark() {
    const mode = (this.getAttribute("theme") || "auto").toLowerCase();
    if (mode === "dark") return true;
    if (mode === "light") return false;
    if (mode === "class") {        // Tailwind's convention: dark exactly when <html class="dark">
      const html = document.documentElement;
      return html.classList.contains("dark") || html.dataset.theme === "dark";
    }
    // auto: what the page (or, in a notebook's iframe, the notebook) says, else the OS setting
    for (const doc of themeDocs()) {
      const t = pageTheme(doc);
      if (t) return t === "dark";
    }
    return matchMedia("(prefers-color-scheme: dark)").matches;
  }

  applyTheme() {
    const dark = this.dark;
    if (this._dark === dark) return;
    this._dark = dark;
    this.root.classList.toggle("dark", dark);
    for (const i of this.instances) i.theme?.(dark);
  }

  /** The widget's params: the `params` JSON, then attributes. With `known` (the names the widget takes),
   *  other attributes are left out, so what a framework or the page adds (hx-get, role, x-data,
   *  Razor's b-xyz) doesn't fail the render; they are listed once in the console. */
  params(known = null) {
    let out = {};
    const raw = this.getAttribute("params");
    if (raw) { try { out = {...JSON.parse(raw)}; } catch (e) { console.warn("pg-widget: params isn't JSON", e); } }
    const ignored = [];
    for (const a of this.attributes) {
      const n = a.name;
      // on<event> handlers (onclick), but not parameters that start with "on" (only-open)
      if (RESERVED.has(n) || n.startsWith("data-") || n.startsWith("aria-") || /^on[a-z]+$/.test(n)) continue;
      if (known && !known.has(snake(n))) { ignored.push(n); continue; }
      out[snake(n)] = a.value;
    }
    if (ignored.length) {
      const note = `${this.getAttribute("name")}: ${ignored.join(", ")}`;
      if (this.ignoredNote !== note) {
        this.ignoredNote = note;
        console.info(`pg-widget ${this.getAttribute("name")}: not sending attribute(s) ${ignored.join(", ")}: ` +
          `not parameters of this widget (it takes ${[...known].join(", ") || "none"})`);
      }
    }
    return out;
  }

  schedule(delay = 150) {
    clearTimeout(this.timer);
    if (this.visible) return;
    this.timer = setTimeout(() => this.load(), delay);
  }

  url(kind, extra = {}, known = null) {
    const api = this.getAttribute("api") || `${BASE}/api/v1`;
    const base = new URL(api, location.href);
    const u = new URL(`${base.pathname.replace(/\/$/, "")}/widgets/${encodeURIComponent(this.getAttribute("name"))}/${kind}`,
      base);
    const key = this.getAttribute("embed-key") || DEFAULT_KEY;
    if (key && !this.getAttribute("api")) u.searchParams.set("key", key);
    if (this.getAttribute("ref")) u.searchParams.set("_ref", this.getAttribute("ref"));
    for (const [k, v] of Object.entries({...this.params(known), ...extra}))
      if (v !== null && v !== undefined && v !== "") u.searchParams.set(k, String(v));
    return u;
  }

  async load() {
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
      this.fail({code: "token_unavailable", message: `The page couldn't get its tenant token (${e.message || e})`});
      return;
    }
    // Send only the attributes the widget takes (its parameter list is fetched once per page).
    const known = await this.accepted();
    if (abort.signal.aborted) return;
    const url = this.url("render", {}, known);
    const t0 = performance.now();
    let res, body;
    for (let attempt = 0; ; attempt++) {
      try {
        res = await apiFetch(url, {signal: abort.signal});
        body = await res.json().catch(() => ({code: "bad_response", message: `HTTP ${res.status}`}));
      } catch (e) {
        if (abort.signal.aborted) return;
        this.fail({code: "network", message: `Can't reach ${url.origin} (${e.message || e})`});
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
  async followed(e) {
    const sel = this.getAttribute("follow");
    const params = e.detail && e.detail.params;
    if (!sel || !params || e.target === this || !(e.target instanceof Element) || !e.target.matches(sel)) return;
    const accepted = await this.accepted();
    const applied = Object.fromEntries(Object.entries(params).filter(([k]) => !accepted || accepted.has(k)));
    // Tell the page (before the attributes change) that what follows comes from `follow`.
    this.emit("follow", {from: e.target.id ? `#${e.target.id}` : e.target.getAttribute("name"), params: applied});
    for (const [k, v] of Object.entries(params)) {
      if (accepted && !accepted.has(k)) continue;
      const attr = k.replace(/_/g, "-");
      if (v === null || v === undefined || v === "") this.removeAttribute(attr);
      else this.setAttribute(attr, typeof v === "object" ? JSON.stringify(v) : String(v));
    }
  }

  /** The parameter names this widget takes (from the API; null if unknown). */
  async accepted() {
    const name = this.getAttribute("name");
    const u = this.url("x");
    u.pathname = u.pathname.replace(/\/x$/, "");
    for (const k of [...u.searchParams.keys()]) if (k !== "key" && k !== "_ref") u.searchParams.delete(k);
    const cacheKey = u.toString();
    if (!META.has(cacheKey)) {
      const names = apiFetch(u)
        .then((r) => (r.ok ? r.json() : null)).then((m) => (m ? new Set(m.params.map((p) => p.name)) : null))
        .catch(() => null);
      META.set(cacheKey, names);
      // A failed lookup isn't kept: the next load asks again (until then every attribute is sent).
      names.then((n) => { if (!n && META.get(cacheKey) === names) META.delete(cacheKey); });
    }
    return META.get(cacheKey);
  }

  emit(kind, detail) {
    this.dispatchEvent(new CustomEvent(`pg-widget:${kind}`, {detail, bubbles: true, composed: true}));
  }

  dispose() {
    for (const i of this.instances) { try { i.dispose?.(); } catch (e) { /* ignore */ } }
    this.instances.clear();
  }

  frame(children, title, meta) {
    // header="none" leaves it out; any other value is the header's text (a dashboard's own words for it)
    const own = this.getAttribute("header");
    if (own && own !== "none") title = own;
    const head = own === "none" || !title ? null
      : el("div", {class: "head", part: "head"}, el("h2", {text: title}), meta ? el("span", {class: "meta", text: meta}) : null);
    return el("div", {class: "frame", part: "frame"}, head, children);
  }

  /** loading | ready | empty | error: on the element as data-state (and :state(...)) for the page's CSS. */
  setState(state) {
    if (this.dataset.state !== state) this.dataset.state = state;
    try {
      for (const s of ["loading", "ready", "empty", "error"]) this.internals?.states?.[s === state ? "add" : "delete"](s);
    } catch (e) { /* CustomStateSet not supported: data-state is enough */ }
  }

  skeleton() {
    this.setState("loading");
    this.dispose();
    this.root.replaceChildren(this.frame(el("div", {class: "skeleton", "aria-busy": "true"},
      el("div", {class: "bar", style: "width:40%"}), el("div", {class: "bar", style: "height:64px"}),
      el("div", {class: "bar", style: "width:70%"})), null));
  }

  fail(err, status) {
    this.dispose();
    this.layout = null;
    this.setState("error");
    // The page decides first: preventDefault() on pg-widget:error (or errors="hide") and the widget draws
    // nothing, so the page can show its own message, hide the widget, or retry.
    const detail = {code: err.code, message: err.message, error_id: err.error_id, status, source: err.source};
    const drawOwn = this.dispatchEvent(new CustomEvent("pg-widget:error", {detail, bubbles: true, composed: true,
      cancelable: true}));
    const setup = SETUP_CODES[err.code];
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

  render(layout) {
    this.dispose();
    this.layout = layout;
    this.setState(layout.empty ? "empty" : "ready");
    const ctx = {
      dark: () => this._dark, palette: () => palette(this), host: this, fmt, layout,
      // For the map's tile requests to this server (the tenant tile gateway): synchronous, so the current token.
      auth: (url) => (url.startsWith(`${BASE}/api/v1/tiles/`)
        ? {"X-Embed-Key": this.getAttribute("embed-key") || DEFAULT_KEY, ...(TOKEN.value ? {Authorization: `Bearer ${TOKEN.value}`} : {})}
        : null),
      add: (inst) => this.instances.add(inst),
      select: (block, row, index, params) => {
        this.pgSelection = {block: block.type, title: block.title, row, index, params: params || null};
        this.emit("select", this.pgSelection);
      },
      lazy: (box, start) => queueMicrotask(() => start().catch((e) => {
        box.replaceChildren(el("div", {class: "notice error"}, el("div", {class: "icon", text: "!"}),
          el("div", {class: "msg", text: `Couldn't draw this block: ${e.message || e}`})));
      })),
    };
    const grid = el("div", {class: "grid", style: `--cols:${Math.max(1, Math.min(3, layout.columns || 2))}`});
    for (const b of layout.blocks || []) {
      const render = RENDER[b.type];
      const span = b.span === "full" ? "span-full" : b.span > 1 ? `span-${b.span}` : "";
      const node = el("section", {class: `block block-${b.type} ${span}`, part: `block block-${b.type}`},
        b.title ? el("h3", {text: b.title}) : null,
        render ? render(b, ctx) : el("div", {text: `(unknown block ${b.type})`}));
      grid.append(node);
    }
    const warn = (layout.warnings || []).length ? el("div", {class: "warn", text: layout.warnings.join(" · ")}) : null;
    this.root.replaceChildren(this.frame([grid, warn].filter(Boolean), layout.title, layout.ref && layout.ref !== "main" ? `preview: ${layout.ref}` : null));
    this.root.classList.toggle("narrow", this.clientWidth < 520);
  }

  /** Re-fetch now (e.g. after changing params programmatically). */
  refresh() { this.layout = null; this.load(); }

  /** Switch tenant: a new token (or token URL), then every widget on the page renders again. */
  static async setToken(token) { TOKEN.url = TOKEN.provider = null; TOKEN.value = token; TOKEN.exp = tokenClaims(token).exp || 0; PgWidget.refreshAll(); }
  static async setTokenUrl(url) { TOKEN.provider = null; TOKEN.url = url; TOKEN.value = null; TOKEN.exp = 0; await tenantToken(true); PgWidget.refreshAll(); }
  /** For apps whose token endpoint needs more than cookies (a bearer header, a CSRF token): an async function
   * returning {token, expires_at} (or the token). Called now and before each token expires. */
  static async setTokenProvider(fn) { TOKEN.url = null; TOKEN.provider = fn; TOKEN.value = null; TOKEN.exp = 0; await tenantToken(true); PgWidget.refreshAll(); }
  static token() { return TOKEN.value; }
  /** Forget the tenant token (the user signed out): widgets render again and show "needs a tenant token"
   *  until a new token, token URL or provider is set. */
  static signOut() { TOKEN.url = TOKEN.provider = null; TOKEN.value = null; TOKEN.exp = 0; PgWidget.refreshAll(); }
  /** The current tenant token, fetched from the page's token URL if there is none yet (no re-render). */
  static ensureToken() { return tenantToken(); }
  static refreshAll() {
    META.clear();
    document.querySelectorAll("pg-widget").forEach((w) => w.refresh());
    document.querySelectorAll("pg-dashboard").forEach((d) => d.refresh());   // (their widgets are drawn again)
  }
}


// --- dashboards ---------------------------------------------------------------------------
// <pg-dashboard name="...">: a published dashboard (docs/dashboards-plan.md), drawn from its layout: a freeform
// canvas (columns of GRID, rows of ROW px) and left/right drawers whose state follows what is selected. Every
// tile is a <pg-widget>; a widget gets its name (and so fetches) only when it is shown.
const GRID = 48, ROW = 8;
const DRAWER_STRIP = 44;
const AUTO_ROWS = 12;      // an auto-height item's height in the layout (the builder draws it so): see flow()   // what a closed drawer leaves showing: its toggle (the .closed transform in the CSS)
const DEVICES = ["desktop", "tablet", "phone"];
const PASS = ["theme", "embed-key", "api", "ref", "params"];   // what a dashboard passes on to its widgets
const asList = (v) => (Array.isArray(v) ? v : v === null || v === undefined ? [] : [v]);
const DASH_CSS = `
*, *::before, *::after { box-sizing: border-box; }
:host { display: block; position: relative; height: 100%; min-height: 420px; min-width: 0;
  --_font: var(--pg-font, var(--font-family-base, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif));
  --_primary: var(--pg-primary, var(--color-cprimary-500, #007BC2));
  --_accent: var(--pg-accent, var(--color-cprimary, #1EAFFB));
  --_radius: var(--pg-radius, 10px); }
:host([hidden]) { display: none; }
.pgd { position: relative; height: 100%; font: 14px/1.45 var(--_font); color: var(--_ink);
  --_ink: var(--pg-ink, var(--color-on-surface-strong, #171717));
  --_muted: var(--pg-muted, var(--color-on-surface, #525252));
  --_line: var(--pg-line, var(--color-outline, #e5e5e5));
  --_panel: var(--pg-panel, rgba(255, 255, 255, .9)); --_canvas: var(--pg-canvas, transparent);
  --_field: var(--pg-field, #ffffff); --_bar: var(--pg-bar, var(--_panel)); color-scheme: light; }
.pgd.dark { color-scheme: dark; --_field: var(--pg-field-dark, rgba(255, 255, 255, .06)); --_ink: var(--pg-ink-dark, var(--color-on-surface-dark-strong, #ffffff));
  --_muted: var(--pg-muted-dark, var(--color-on-surface-dark, #a3a3a3));
  --_line: var(--pg-line-dark, var(--color-outline-dark, #333333));
  --_panel: var(--pg-panel-dark, rgba(0, 0, 0, .62)); }
.board { display: flex; flex-direction: column; height: 100%; overflow: hidden; background: var(--_canvas); }
.area { position: relative; flex: 1 1 auto; min-height: 0; }
.topbar { flex: none; position: relative; z-index: 30; display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px;
  padding: 8px 14px; background: var(--_bar); border-bottom: 1px solid var(--_line); backdrop-filter: blur(8px); }
/* A canvas taller than the board (rows below the fold) scrolls; the top bar and the drawers stay put. */
.canvas { position: absolute; inset: 0; overflow: auto; overscroll-behavior: contain; transition: left .2s ease, right .2s ease; }
.cell { position: absolute; min-width: 0; }
.cell.fill > pg-widget { height: 100%; }
/* A gutter between cards: a framed widget in a cell of a set height sits inset from the cell's edges (the builder
   draws the same inset, CARD_GAP). Frameless widgets (over a map, say) keep their cell's exact edges. */
.cell.card { padding: 5px; box-sizing: border-box; }
.derived .canvas { display: flex; flex-direction: column; gap: 8px; overflow: auto; padding: 8px; }
.derived .cell { position: relative; inset: auto !important; width: auto !important; height: auto !important; }
.derived .cell.fill { flex: 1 1 auto; min-height: 320px; margin: -8px -8px 0; }
.derived .cell.fill > pg-widget { position: absolute; inset: 0; }
.surface { background: var(--_panel); color: var(--_ink); border: 1px solid color-mix(in srgb, var(--_line) 70%, transparent);
  border-radius: var(--_radius); box-shadow: 0 12px 32px rgba(0, 0, 0, .28); backdrop-filter: blur(8px); }
.filters { display: grid; gap: 12px; }
.filters.box { padding: 14px; }
.filters .head { font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .06em; color: var(--_muted); }
.filters.row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; }
.filter { display: grid; gap: 5px; min-width: 0; font-size: 12px; font-weight: 600; color: var(--_ink); }
.filters.row .filter { display: flex; align-items: center; gap: 8px; }
.filter .pick { display: flex; gap: 6px; min-width: 0; }
.filter .drop { position: relative; display: block; min-width: 0; flex: 1 1 auto; }
.filter .drop::after { content: ""; position: absolute; right: 11px; top: 50%; width: 6px; height: 6px; margin-top: -5px;
  border: solid var(--_muted); border-width: 0 1.5px 1.5px 0; transform: rotate(45deg); pointer-events: none; }
.filter select, .filter input { font: 500 13px/1.3 var(--_font); color: var(--_ink); background: var(--_field);
  border: 1px solid var(--_line); border-radius: calc(var(--_radius) - 2px); padding: 6px 30px 6px 10px; min-width: 0;
  width: 100%; max-width: 100%; appearance: none; -webkit-appearance: none; cursor: pointer; }
.filters.row .filter select { width: auto; min-width: 150px; max-width: 260px; }
.filter input { cursor: text; padding-right: 10px; width: 130px; flex: none; }
.filter select:hover { border-color: color-mix(in srgb, var(--_accent) 60%, var(--_line)); }
.filter select:focus-visible, .filter input:focus-visible { outline: 2px solid var(--_accent); outline-offset: 1px; }
.filter select.set { border-color: var(--_accent); box-shadow: inset 0 0 0 1px var(--_accent); }
.derived .filters.box { padding: 10px 12px; }
/* A narrow top bar (a phone): the filters fold behind a button; open, in two columns, label above. */
.topbar { container-type: inline-size; }
.topbar .fold { display: none; }
@container (max-width: 600px) {
  .topbar .fold { display: inline-flex; align-items: center; gap: 6px; font: 600 13px var(--_font); color: var(--_ink);
    background: var(--_field); border: 1px solid var(--_line); border-radius: calc(var(--_radius) - 2px); padding: 6px 12px;
    cursor: pointer; }
  .topbar .fold::after { content: ""; width: 6px; height: 6px; margin: -3px 0 0 2px; border: solid var(--_muted);
    border-width: 0 1.5px 1.5px 0; transform: rotate(45deg); }
  .topbar.open .fold::after { transform: rotate(225deg); margin-top: 3px; }
  /* to the filters' own height (interpolate-size, on them: a container query can't style the container itself;
     a ceiling far above their height made the opening a snap) */
  .topbar > .filters { interpolate-size: allow-keywords; overflow: hidden; height: auto; transition: height .28s ease, opacity .22s ease, margin .28s ease; }
  .topbar:not(.open) > .filters { height: 0; opacity: 0; margin-top: -8px; pointer-events: none; }
}
@container (max-width: 600px) {
  .filters.row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px 10px; width: 100%; }
  .filters.row .filter { display: grid; gap: 4px; }
  .filters.row .filter:has(input) { grid-column: 1 / -1; }
  .filters.row .filter select { width: 100%; min-width: 0; max-width: none; }
  .filter input { width: 40%; }
}
.drawer { position: absolute; z-index: 20; top: 16px; max-height: calc(100% - 32px); width: var(--w, 380px);
  max-width: calc(100% - 32px); display: flex; flex-direction: column; overflow: hidden; }
.drawer.right { right: 16px; } .drawer.left { left: 16px; }
.drawer[hidden] { display: none; }
/* Beside the canvas (push) and over it (overlay) look the same: a full-height panel at the edge. Over it, a soft
   shadow on the inner edge says the canvas carries on underneath. */
.drawer.push, .drawer.overlay { top: 0; bottom: 0; max-height: none; max-width: 60%; border-radius: 0; box-shadow: none; }
.drawer.push.right, .drawer.overlay.right { right: 0; border-width: 0 0 0 1px; }
.drawer.push.left, .drawer.overlay.left { left: 0; border-width: 0 1px 0 0; }
.drawer.overlay.right { box-shadow: -8px 0 24px -12px rgba(0, 0, 0, .35); }
.drawer.overlay.left { box-shadow: 8px 0 24px -12px rgba(0, 0, 0, .35); }
.drawer.sheet { top: auto; bottom: 8px; left: 8px; right: 8px; width: auto; max-width: none; max-height: 60%; }
.drawer .bar { display: flex; align-items: center; gap: 8px; padding: 10px 12px 0 16px; min-height: 36px; }
.drawer .bar .title { font-size: 16px; font-weight: 700; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.drawer .bar .back { flex: 1; text-align: left; }
.drawer .body { overflow: auto; padding: 12px 16px 16px; flex: 1 1 auto; min-height: 0; }
.drawer .state { display: grid; gap: 14px; align-content: start; }
.drawer .state[hidden] { display: none; }
.drawer pg-widget { --pg-surface: transparent; --pg-surface-dark: transparent; }
/* Closing slides a side drawer out past its edge (over the canvas or beside it alike), leaving a strip with its
   button; its content keeps its width meanwhile (no reflow) and is hidden once it's out. */
.drawer:not(.sheet) { transition: transform .2s ease; }
.drawer.right:not(.sheet).closed { transform: translateX(calc(100% - 44px)); }   /* DRAWER_STRIP */
.drawer.left:not(.sheet).closed { transform: translateX(calc(-100% + 44px)); }
.drawer:not(.sheet).closed .body, .drawer:not(.sheet).closed .bar > :not(.toggle) { visibility: hidden; transition: visibility 0s .2s; }
.drawer:not(.sheet).closed .toggle { position: absolute; top: 8px; }
.drawer.right:not(.sheet).closed .toggle { left: 8px; } .drawer.left:not(.sheet).closed .toggle { right: 8px; }
@media (prefers-reduced-motion: reduce) { .drawer, .canvas, .drawer .body, .topbar > .filters { transition: none !important; animation: none !important; } }
.drawer.sheet.closed { width: auto; }
/* A bottom sheet slides up when it appears, and its body folds and unfolds rather than jumping. */
.drawer.sheet { animation: pg-sheet-in .25s ease; }
@keyframes pg-sheet-in { from { transform: translateY(24px); opacity: 0; } }
.drawer.sheet .body { max-height: 60vh; transition: max-height .25s ease, opacity .2s ease, padding .25s ease; }
.drawer.sheet.closed .body { max-height: 0; opacity: 0; padding-top: 0; padding-bottom: 0; overflow: hidden; }
.drawer.sheet.closed .bar > :not(.toggle) { display: none; }
.drawer.sheet.closed .bar { padding: 6px; }
.drawer.sheet.closed .bar > .title, .drawer.sheet.closed .bar > .back { display: block; }
button { font: inherit; color: inherit; }
.back { background: none; border: 0; padding: 0; color: var(--_accent); font-weight: 600; cursor: pointer; }
.toggle { background: none; border: 1px solid var(--_line); border-radius: 6px; width: 28px; height: 28px; cursor: pointer;
  display: grid; place-items: center; color: var(--_muted); flex: none; }
.toggle:hover { color: var(--_ink); border-color: var(--_accent); }
.notice { display: grid; place-items: center; height: 100%; padding: 24px; color: var(--_muted); text-align: center; }
.notice b { display: block; color: var(--_ink); margin-bottom: 4px; }
`;
let DASH_SHEET = null;
function dashSheet() {
  if (!DASH_SHEET) { DASH_SHEET = new CSSStyleSheet(); DASH_SHEET.replaceSync(DASH_CSS); }
  return DASH_SHEET;
}

function apiUrl(host, path) {
  const base = new URL(host?.getAttribute("api") || `${BASE}/api/v1`, location.href);
  const u = new URL(`${base.pathname.replace(/\/$/, "")}/${path}`, base);
  const key = host?.getAttribute("embed-key") || DEFAULT_KEY;
  if (key && !host?.getAttribute("api")) u.searchParams.set("key", key);
  if (host?.getAttribute("ref")) u.searchParams.set("_ref", host.getAttribute("ref"));
  return u;
}

class PgDashboard extends HTMLElement {
  static get observedAttributes() { return ["name", "device", "theme"]; }

  constructor() {
    super();
    this.attachShadow({mode: "open"});
    this.shadowRoot.adoptedStyleSheets = [dashSheet()];
    this.root = el("div", {class: "pgd", part: "root"});
    this.shadowRoot.append(this.root);
    this.tick = 0;
  }

  connectedCallback() {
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
    this.onSelect = (e) => this.selected(e);
    this.shadowRoot.addEventListener("pg-widget:select", this.onSelect);
    this.applyTheme();
    this.load();
  }

  disconnectedCallback() {
    this.htmlObserver?.disconnect(); this.sizeObserver?.disconnect();
    this.media?.removeEventListener("change", this.onMedia);
    this.shadowRoot.removeEventListener("pg-widget:select", this.onSelect);
    this.abort?.abort();
  }

  attributeChangedCallback(name, old, value) {
    if (!this.isConnected || old === value) return;
    if (name === "theme") {
      this.applyTheme();
      this.shadowRoot.querySelectorAll("pg-widget").forEach((w) => (value ? w.setAttribute("theme", value) : w.removeAttribute("theme")));
    } else if (name === "device") { if (this.dash) this.build(); }
    else this.load();
  }

  get dark() { return Object.getOwnPropertyDescriptor(PgWidget.prototype, "dark").get.call(this); }
  applyTheme() { this.root.classList.toggle("dark", this.dark); }

  /** desktop | tablet | phone: the device attribute, else by the element's width. */
  device() {
    const forced = this.getAttribute("device");
    if (DEVICES.includes(forced)) return forced;
    const w = this.clientWidth || window.innerWidth;
    return w < 640 ? "phone" : w < 1024 ? "tablet" : "desktop";
  }

  emit(kind, detail) {
    this.dispatchEvent(new CustomEvent(`pg-dashboard:${kind}`, {detail, bubbles: true, composed: true}));
  }

  notice(title, text) {
    this.root.replaceChildren(el("div", {class: "notice", role: "status"}, el("div", {}, el("b", {text: title}), text)));
  }

  async load() {
    const name = this.getAttribute("name");
    if (!name && this.given) { this.setDashboard(this.given); return; }
    if (!name) { this.notice("No dashboard", "pg-dashboard needs a name attribute."); return; }
    this.abort?.abort();
    const abort = (this.abort = new AbortController());
    this.dash = null;
    this.notice("Loading…", "");
    let res, body;
    try {
      await tenantToken();
      res = await apiFetch(apiUrl(this, `dashboards/${encodeURIComponent(name)}`), {signal: abort.signal});
      body = await res.json().catch(() => ({code: "bad_response", message: `HTTP ${res.status}`}));
    } catch (e) {
      if (abort.signal.aborted) return;
      body = {code: "network", message: String(e.message || e)};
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
    this.dash = body;
    this.filterValues = {};
    this.selection = {};
    this.reloads = {};
    this.build();
    this.emit("loaded", {name: body.name, title: body.title, version: body.version, device: this.current.device,
      unavailable: body.unavailable});
  }

  /** Draw the layout for the current device type (a derived one stacks the desktop canvas). */
  build() {
    const all = this.dash.layout.layouts || {};
    const device = this.device();
    let lay = all[device], derived = false;
    if (lay && lay.derived_from) { lay = all[lay.derived_from]; derived = true; }
    if (!lay) { lay = all.desktop; derived = device !== "desktop"; }
    this.current = {device, derived, layout: lay};
    this.items = new Map();     // item id -> {spec, node}
    this.foldButton = null;
    this.flowing?.disconnect();
    this.flowing = null;
    this.reloads = {};          // filter id -> reloads of its dropdowns' options (filters it depends on changed)
    for (const d of Object.values(this.drawers || {})) d.sized?.disconnect();
    this.drawers = {};
    const canvas = el("div", {class: "canvas", part: "canvas"});
    const cells = [...(lay.canvas || [])];
    if (derived) cells.sort((a, b) => (a.h === "fill") - (b.h === "fill") || (a.y || 0) - (b.y || 0) || (a.x || 0) - (b.x || 0));
    const placed = [];
    for (const spec of cells) {
      const node = this.item(spec, "canvas");
      if (!node) continue;
      const cell = el("div", {class: `cell ${spec.h === "fill" ? "fill" : spec.h === "auto" ? "auto" : ""}`, part: "cell"});
      if (!derived) {
        cell.style.left = `${(spec.x / GRID) * 100}%`;
        cell.style.width = `${(spec.w / GRID) * 100}%`;
        cell.style.top = `${(spec.y || 0) * ROW}px`;
        if (spec.h === "fill") cell.style.bottom = "0";
        else if (spec.h !== "auto") {
          cell.style.height = `${spec.h * ROW}px`;
          if (node.localName === "pg-widget") {
            node.setAttribute("stretch", "");
            if (!node.hasAttribute("frameless")) cell.classList.add("card");   // the gutter is between framed cards
          }
        } else if (node.localName === "pg-widget" && !node.hasAttribute("frameless")) cell.classList.add("card");
        cell.style.zIndex = String(spec.z || 0);
      }
      cell.append(node);
      canvas.append(cell);
      placed.push({spec, cell, node});
      if (node.localName === "pg-widget") this.activate(node);
    }
    if (!derived) this.flow(placed);
    const area = el("div", {class: "area"}, canvas);
    const board = el("div", {class: `board ${derived ? "derived" : ""}`});
    const top = lay.top && this.topbar(lay.top);
    if (top) board.append(top);
    board.append(area);
    for (const side of ["left", "right"]) if (lay[side]) area.append(this.drawer(side, lay[side], derived, canvas));
    this.root.replaceChildren(board);
  }

  /** Auto height on the canvas: an item with h "auto" takes its content's height, and the items below it (in
   *  columns it shares) move by the difference, keeping the gaps the layout has. The layout is drawn with an auto
   *  item AUTO_ROWS tall (the editor's placeholder), so that is what "below" and the gaps are measured from.
   *  Laid out again whenever an auto item's content changes size (it loads, the screen narrows). */
  flow(placed) {
    const autos = placed.filter((p) => p.spec.h === "auto");
    if (!autos.length) return;
    const items = placed.filter((p) => p.spec.h !== "fill").sort((a, b) => (a.spec.y || 0) - (b.spec.y || 0));
    const relayout = () => {
      const done = [];
      for (const p of items) {
        const y = (p.spec.y || 0) * ROW, x0 = p.spec.x || 0, x1 = x0 + (p.spec.w || GRID);
        let top = null;
        for (const a of done) {
          const shares = a.x0 < x1 && x0 < a.x1;
          if (shares && a.nominal <= y + 0.5) top = Math.max(top ?? -Infinity, a.bottom + (y - a.nominal));
        }
        top = top ?? y;
        const auto = p.spec.h === "auto";
        const height = auto ? p.cell.offsetHeight : p.spec.h * ROW;     // the cell: the card and its gutter
        p.cell.style.top = `${Math.round(top)}px`;
        done.push({x0, x1, nominal: y + (auto ? AUTO_ROWS : p.spec.h) * ROW, bottom: top + height});
      }
    };
    let queued = false;
    this.flowing = new ResizeObserver(() => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; relayout(); });
    });
    for (const p of autos) this.flowing.observe(p.node);
    relayout();
  }

  /** The bar fixed across the top (above the canvas and the drawers): its filters in a row. Left out when
   *  nothing in it has anything to offer. */
  topbar(spec) {
    const bar = el("div", {class: "topbar", part: "topbar"});
    for (const it of spec.items || []) { const n = this.item(it, "top"); if (n) bar.append(n); }
    if (!bar.children.length) return null;
    // On a narrow screen the filters fold behind one button (how many are set on it), not a third of the screen.
    const fold = el("button", {type: "button", class: "fold", part: "filters-toggle", "aria-expanded": "false",
      onclick: () => { const open = bar.classList.toggle("open"); fold.setAttribute("aria-expanded", String(open)); }});
    this.foldButton = fold;
    this.foldCount();
    bar.prepend(fold);
    return bar;
  }

  foldCount() {
    if (!this.foldButton) return;
    const n = Object.values(this.filterValues || {}).filter((v) => v !== null && v !== undefined && v !== "").length;
    this.foldButton.textContent = n ? `Filters · ${n} set` : "Filters";
  }

  /** A canvas, top bar or drawer item: a <pg-widget> (no name yet) or filters; null if the viewer can't use it. */
  item(spec, where = "panel") {
    if (spec.kind === "filters") {
      const node = this.filtersNode(spec, where);
      if (node) this.items.set(spec.id, {spec, node});
      return node;
    }
    if (!spec.widget || (this.dash.unavailable || []).includes(spec.widget)) return null;
    const w = el("pg-widget", {"data-item": spec.id, "data-widget": spec.widget, part: `item item-${spec.id}`});
    for (const a of PASS) if (this.hasAttribute(a)) w.setAttribute(a, this.getAttribute(a));
    for (const [k, v] of Object.entries(spec.attrs || {})) {
      if (v === true) w.setAttribute(k, ""); else if (v !== false && v !== null && v !== undefined) w.setAttribute(k, String(v));
    }
    this.items.set(spec.id, {spec, node: w});
    return w;
  }

  /** Show a widget: its bound parameters first, then its name (so it fetches once, with them). A widget still
   *  missing a required parameter (a card before a location is picked) waits, hidden, instead of failing. */
  activate(w) {
    const it = this.items.get(w.dataset.item);
    this.bind(it.spec, w);
    w.dataset.active = "1";
    this.gate(w);
  }

  gate(w) {
    if (w.dataset.active !== "1") return;
    const missing = (this.dash.needs?.[w.dataset.widget] || []).filter((p) => !w.hasAttribute(p.replace(/_/g, "-")));
    w.hidden = missing.length > 0;
    if (!missing.length && !w.hasAttribute("name")) w.setAttribute("name", w.dataset.widget);
  }

  /** Set a widget's parameters from its bindings: fixed values, filters, and the latest selection in its sources. */
  bind(spec, w) {
    const set = (param, v) => {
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

  rebind(test) {
    for (const {spec, node} of this.items.values())
      if (node.localName === "pg-widget" && node.dataset.active === "1" && test(spec)) { this.bind(spec, node); this.gate(node); }
    for (const [side, d] of Object.entries(this.drawers || {})) if (d.current) this.fit(side);
  }

  /** Leave out a drawer whose state shows nothing (an empty default, or widgets still waiting for input). */
  fit(side) {
    const d = this.drawers[side];
    const empty = ![...d.bodies[d.current].children].some((c) => !c.hidden);
    d.node.hidden = empty;
    if (d.mode === "push") d.canvas.style[side] = `${this.covered(side)}px`;
    this.inset(side);
  }

  /** A drawer over the canvas (overlay): the width it covers, as --pg-inset-<side> on the canvas, so a map under
   *  it keeps its buttons, legend and credits in the part still showing. */
  inset(side) {
    const d = this.drawers[side];
    if (d.mode === "sheet") {   // a bottom sheet (a phone): the map's bottom corners sit above it
      if (!d.sized) { d.sized = new ResizeObserver(() => this.inset(side)); d.sized.observe(d.node); }
      d.canvas.style.setProperty("--pg-inset-bottom", d.node.hidden ? "0px" : `${d.node.offsetHeight + 8}px`);
      return;
    }
    d.canvas.style.setProperty(`--pg-inset-${side}`, d.mode === "overlay" ? `${this.covered(side)}px` : "0px");
  }

  /** How much of the canvas's side a drawer takes: its width open, the strip with its toggle closed (the canvas
   *  makes room for that too, so nothing is cut off under it), nothing when it is hidden. */
  covered(side) {
    const d = this.drawers[side];
    if (d.node.hidden) return 0;
    return d.open ? d.width : DRAWER_STRIP;
  }

  /** Filters as dropdowns ("All" first): a box on the canvas, a column in a drawer, a row in the top bar. A
   *  filters item shows the filters it lists (else all); a filter with nothing to offer is left out. Options are
   *  the server's list, or (a filter on a widget parameter's lookup) asked of that lookup, kept to the tenant. */
  filtersNode(spec, where) {
    const ids = Array.isArray(spec.filters) ? spec.filters : null;
    const filters = (this.dash.filters || []).filter((f) => (!ids || ids.includes(f.id)) && ((f.values || []).length || f.lookup));
    if (!filters.length) return null;
    const row = where === "top";
    const box = el("div", {class: `filters ${row ? "row" : where === "canvas" ? "box surface" : ""}`, part: "filters",
      role: "group", "aria-label": "Filters"}, where === "canvas" ? el("div", {class: "head", text: "Filters"}) : null);
    for (const f of filters) box.append(this.filterNode(f));
    return box;
  }

  filterNode(f) {
    const sel = el("select", {"data-filter": f.id, "aria-label": f.label || f.id, onchange: () => this.pick(f, sel.value || null)});
    // Left empty, the widgets take their own default: the empty option then says what that is ("Last 12 months"),
    // and the default isn't listed twice; with no shared default, empty means "All".
    // A value without a label: a plain lowercase word reads as one ("north" -> "North", "location_type" -> ...).
    const named = (v) => (f.labels && f.labels[String(v)])
      ?? (/^[a-z][a-z_ -]*$/.test(String(v)) ? String(v).charAt(0).toUpperCase() + String(v).slice(1).replace(/_/g, " ") : String(v));
    const dflt = f.default !== undefined && f.default !== null ? String(f.default) : null;
    const all = () => el("option", {value: "", text: dflt !== null ? named(dflt) : "All"});
    const pick = el("span", {class: "pick"}, el("span", {class: "drop"}, sel));
    const setOptions = (rows) => {
      const now = this.filterValues[f.id] || "";
      const opts = [all(), ...rows.filter((r) => dflt === null || String(r.value) !== dflt)
        .map((r) => el("option", {value: String(r.value), text: String(r.label ?? r.value)}))];
      if (now && !rows.some((r) => String(r.value) === now)) opts.push(el("option", {value: now, text: this.filterLabels?.[f.id] || now}));
      sel.replaceChildren(...opts);
      sel.value = now;
      sel.classList.toggle("set", !!now);
    };
    if (f.lookup) {
      const LIMIT = 100;
      let search = null, timer = null, seq = 0;
      const load = async (q = "", {narrowed = false} = {}) => {
        const mine = ++seq;
        try {
          const u = apiUrl(this, `widgets/${encodeURIComponent(f.lookup.widget)}/lookup/${encodeURIComponent(f.lookup.param)}`);
          u.searchParams.set("q", q);
          u.searchParams.set("limit", String(LIMIT));
          for (const [k, v] of Object.entries(this.passParams())) if (k.startsWith("_")) u.searchParams.set(k, v);
          // What its options depend on (a Subcategory on its Category): the filters that set those parameters.
          for (const [param, by] of Object.entries(f.depends || {}))
            if (this.filterValues[by]) u.searchParams.set(`p.${param}`, this.filterValues[by]);
          const res = await apiFetch(u);
          const rows = res.ok ? await res.json() : [];
          if (mine !== seq) return;
          // A filter it depends on changed, and the value chosen isn't among the new options: clear it.
          const now = this.filterValues[f.id];
          if (narrowed && now && Array.isArray(rows) && rows.length < LIMIT && !rows.some((r) => String(r.value) === now)) {
            this.pick(f, null);
            setOptions(rows);
            return;
          }
          setOptions(Array.isArray(rows) ? rows : []);
          // A long list gets a search field beside it (the lookup searches on the server).
          if (!search && rows.length >= LIMIT && !q) {
            search = el("input", {type: "search", placeholder: "Search…", "aria-label": `Search ${f.label || f.id}`,
              oninput: () => { clearTimeout(timer); timer = setTimeout(() => load(search.value.trim()), 250); }});
            pick.prepend(search);
          }
        } catch (e) { if (mine === seq) setOptions([]); }
      };
      setOptions([]);
      load();
      if (f.depends) ((this.reloads ||= {})[f.id] ||= []).push(() => load(search?.value.trim() || "", {narrowed: true}));
    } else setOptions(f.values.map((v) => ({value: v, label: named(v)})));
    return el("label", {class: "filter", part: "filter"}, el("span", {text: f.label || f.id}), pick);
  }

  /** The `params` attribute's values (the builder's preview passes _tenant and _dash this way). */
  passParams() {
    try { return JSON.parse(this.getAttribute("params") || "{}") || {}; } catch (e) { return {}; }
  }

  /** A filter's value chosen: every dropdown of it agrees, the widgets bound to it follow, drawers go home. */
  pick(f, v) {
    if ((this.filterValues[f.id] || null) === (v || null)) return;
    this.filterValues[f.id] = v;
    (this.filterLabels ||= {})[f.id] = null;
    [...this.shadowRoot.querySelectorAll("select[data-filter]")].filter((s) => s.dataset.filter === f.id).forEach((s) => {
      if (v && ![...s.options].some((o) => o.value === v)) s.append(el("option", {value: v, text: v}));
      s.value = v || "";
      s.classList.toggle("set", !!v);
      if (v && s.selectedOptions[0]) this.filterLabels[f.id] = s.selectedOptions[0].textContent;
    });
    this.foldCount();
    this.rebind((spec) => Object.values(spec.params || {}).some((b) => b && b.filter === f.id));
    for (const side of Object.keys(this.drawers)) this.show(side, this.drawers[side].home);
    this.emit("filter", {filter: f.id, dimension: f.dimension || null, value: v});
    // Filters whose options depend on this one ask again (and let go of a value that no longer fits).
    for (const g of this.dash.filters || [])
      if (g.id !== f.id && Object.values(g.depends || {}).includes(f.id)) for (const reload of this.reloads?.[g.id] || []) reload();
  }

  drawer(side, spec, derived, canvas) {
    const home = (spec.states.find((s) => s.when === null || s.when === undefined) || spec.states[0]).id;
    const mode = derived ? "sheet" : spec.mode === "push" ? "push" : "overlay";
    const width = Math.max(160, Math.min(800, spec.width || 380));
    const bar = el("div", {class: "bar"});
    const body = el("div", {class: "body"});
    const node = el("aside", {class: `drawer ${side} ${mode} surface`, part: `drawer drawer-${side}`, style: `--w:${width}px`},
      bar, body);
    const d = (this.drawers[side] = {spec, node, bar, body, home, mode, width, canvas, bodies: {}, open: false, current: null});
    const toggle = el("button", {class: "toggle", type: "button", onclick: () => this.open(side, !d.open)});
    d.toggle = toggle;
    this.show(side, home, {quiet: true});
    this.open(side, derived ? false : spec.open !== false);
    return node;
  }

  open(side, open) {
    const d = this.drawers[side];
    d.open = open;
    d.node.classList.toggle("closed", !open);
    d.toggle.textContent = d.mode === "sheet" ? (open ? "▾" : "▴") : (open === (side === "right") ? "›" : "‹");
    d.toggle.setAttribute("aria-label", open ? "Hide" : "Show");
    d.toggle.setAttribute("aria-expanded", String(open));
    if (d.mode === "push") d.canvas.style[side] = `${this.covered(side)}px`;
    this.inset(side);
  }

  /** Show one of a drawer's states (its widgets made on first show; the others' hidden, so they don't fetch). */
  show(side, id, {quiet = false} = {}) {
    const d = this.drawers[side];
    const st = d.spec.states.find((s) => s.id === id);
    if (!st) return;
    if (!d.bodies[id]) {
      const box = el("div", {class: "state", "data-state": id});
      for (const spec of st.items || []) { const n = this.item(spec, "drawer"); if (n) box.append(n); }
      d.bodies[id] = box;
      d.body.append(box);
    }
    for (const [sid, box] of Object.entries(d.bodies)) {
      box.hidden = sid !== id;
      box.querySelectorAll("pg-widget").forEach((w) => {
        if (sid === id) this.activate(w); else { w.hidden = true; w.dataset.active = ""; }
      });
    }
    // A state with nothing to show leaves the drawer out (an empty default doesn't take room); a selection
    // that brings content shows it again.
    d.current = id;
    this.fit(side);                                                       // held-back widgets don't count
    const homeTitle = d.spec.states.find((s) => s.id === d.home)?.title;
    d.bar.replaceChildren(id === d.home
      ? el("div", {class: "title", text: st.title || ""})
      : el("button", {class: "back", type: "button", text: `← ${homeTitle || "Back"}`, onclick: () => this.show(side, d.home)}),
    d.toggle);
    d.current = id;
    if (!quiet) { if (id !== d.home || d.mode !== "sheet") this.open(side, true); this.emit("state", {drawer: side, state: id}); }
  }

  /** A selection in one of the widgets: the widgets bound to it follow, and a drawer state that waits for it shows. */
  selected(e) {
    const w = e.target;
    const id = w?.dataset?.item;
    const params = e.detail && e.detail.params;
    if (!id || !params) return;
    this.selection[id] = {params, t: ++this.tick};
    this.emit("select", {item: id, widget: w.dataset.widget, params});
    // Filters that follow a selection here: a click on a chart narrows the whole page.
    for (const f of this.dash.filters || []) {
      const fo = f.follow;
      if (fo && asList(fo.from).includes(id) && fo.param in params)
        this.pick(f, params[fo.param] === null || params[fo.param] === undefined || params[fo.param] === "" ? null : String(params[fo.param]));
    }
    this.rebind((spec) => Object.values(spec.params || {}).some((b) => b && asList(b.from).includes(id)));
    for (const [side, d] of Object.entries(this.drawers)) {
      const st = d.spec.states.find((s) => s.when && asList(s.when.from).includes(id) &&
        asList(s.when.param).some((p) => params[p] !== null && params[p] !== undefined && params[p] !== ""));
      if (st) this.show(side, st.id);
    }
  }

  /** Draw a dashboard given as data ({layout, filters, unavailable}, as the API answers it) instead of one
   *  loaded by name: the gallery's builder previews its draft this way. */
  setDashboard(dash) {
    this.given = dash;
    this.dash = dash;
    this.filterValues = {};
    this.selection = {};
    this.reloads = {};
    this.build();
  }

  /** Load again (a new tenant token, or the dashboard was republished). */
  refresh() { this.load(); }

  /** The dashboards this page (its embed key, and tenant) may open: [{name, title, description, audience, devices}]. */
  static async list({key, api} = {}) {
    const host = el("div", {});
    if (key) host.setAttribute("embed-key", key);
    if (api) host.setAttribute("api", api);
    const res = await apiFetch(apiUrl(host, "dashboards"));
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(body.message || `HTTP ${res.status}`), {code: body.code, status: res.status});
    return body.dashboards || [];
  }
}

if (!customElements.get("pg-widget")) customElements.define("pg-widget", PgWidget);
if (!customElements.get("pg-dashboard")) customElements.define("pg-dashboard", PgDashboard);
export { PgWidget, PgDashboard };
