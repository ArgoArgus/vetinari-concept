/** Requests to the widget API: the embed key's page and, for tenant pages, the tenant token. */

import {BASE, DEFAULT_KEY} from "./script";
import {refreshable, tenantToken} from "./token";

export async function apiFetch(url: URL, init: RequestInit = {}, retried = false): Promise<Response> {
  const token = await tenantToken();
  const headers = {...(init.headers as Record<string, string> || {}), ...(token ? {Authorization: `Bearer ${token}`} : {})};
  const res = await fetch(url, {...init, headers, mode: "cors",
    credentials: url.origin === location.origin ? "same-origin" : "omit"});
  if (res.status === 401 && refreshable() && !retried) {
    const body = await res.clone().json().catch(() => ({}));
    if (body.code === "token_expired" || body.code === "bad_token") { await tenantToken(true); return apiFetch(url, init, true); }
  }
  return res;
}

/** An API URL for an element (its api, embed-key and ref attributes, else the script's server and key). */
export function apiUrl(host: Element | null | undefined, path: string): URL {
  const base = new URL(host?.getAttribute("api") || `${BASE}/api/v1`, location.href);
  const u = new URL(`${base.pathname.replace(/\/$/, "")}/${path}`, base);
  const key = host?.getAttribute("embed-key") || DEFAULT_KEY;
  if (key && !host?.getAttribute("api")) u.searchParams.set("key", key);
  const ref = host?.getAttribute("ref");
  if (ref) u.searchParams.set("_ref", ref);
  return u;
}
