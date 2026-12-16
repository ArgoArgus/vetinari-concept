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

// The code is in embed/ (docs/web-plan.md): widget/ (<pg-widget>, its blocks and styles), dashboard/
// (<pg-dashboard>: layout, filters, drawers), and what both use (the API, tenant tokens, theme, formatting).
import {PgWidget} from "./embed/widget/element";
import {PgDashboard} from "./embed/dashboard/element";
import {fmt} from "./embed/format";

if (!customElements.get("pg-widget")) customElements.define("pg-widget", PgWidget);
if (!customElements.get("pg-dashboard")) customElements.define("pg-dashboard", PgDashboard);
export {PgWidget, PgDashboard, fmt};
