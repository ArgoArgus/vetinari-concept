/** Tenant tokens. Where they come from: a URL on the host's own backend (data-token-url, same-origin GET with the
 *  user's cookies), a function the page sets (setTokenProvider, for apps that authenticate otherwise), or one fixed
 *  token (data-token, an issued token: never refreshed). Fetched tokens are refreshed a minute before they
 *  expire. */

import {SCRIPT_EL} from "./script";

export type TokenAnswer = string | { token: string; expires_at?: number };
export type TokenProvider = () => TokenAnswer | Promise<TokenAnswer>;

export const TOKEN: {
  url: string | null;
  provider: TokenProvider | null;
  value: string | null;
  exp: number;
  pending: Promise<string> | null;
} = {url: SCRIPT_EL?.dataset.tokenUrl || null, provider: null, value: SCRIPT_EL?.dataset.token || null,
  exp: 0, pending: null};

export const refreshable = (): boolean => !!(TOKEN.url || TOKEN.provider);

export function tokenClaims(t: string): { exp?: number; [claim: string]: unknown } {
  try { return JSON.parse(atob(t.split(".")[0].replace(/-/g, "+").replace(/_/g, "/"))); } catch { return {}; }
}

export async function tenantToken(force = false): Promise<string | null> {
  if (!refreshable()) return TOKEN.value;
  const now = Date.now() / 1000;
  if (!force && TOKEN.value && TOKEN.exp - now > 60) return TOKEN.value;
  if (!TOKEN.pending) {
    const provider = TOKEN.provider, url = TOKEN.url;
    const fetched: Promise<TokenAnswer> = provider ? Promise.resolve().then(() => provider())
      : fetch(url as string, {credentials: "same-origin", cache: "no-store"})
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`the page's token URL answered HTTP ${r.status}`))));
    TOKEN.pending = fetched
      .then((answer) => {
        const t = typeof answer === "string" ? {token: answer} : answer;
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

let tokenErrorSent = 0;
/** A failed token fetch, once per few seconds for the whole page: the app can sign the user in again. */
export function tokenError(e: unknown): void {
  if (Date.now() - tokenErrorSent < 5000) return;
  tokenErrorSent = Date.now();
  document.dispatchEvent(new CustomEvent("pg-widget:token-error", {detail: {message: String((e as Error)?.message || e)}}));
}

// Keep a fetched token fresh in the background, so maps (whose tile requests can't wait) always have one.
// Background tabs throttle timers, so also refresh when the tab is shown again (a map's next tiles need it).
setInterval(() => { if (refreshable() && TOKEN.value) tenantToken().catch(() => {}); }, 30_000);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && refreshable() && TOKEN.value) tenantToken().catch(() => {});
});
