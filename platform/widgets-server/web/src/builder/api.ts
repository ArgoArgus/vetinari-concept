/** The gallery API (same origin, the viewer's sign-in): a JSON request, an Error with the API's message (and
 *  its body's fields: code, problems, ...) when it fails. */

import type {Rule} from "./types";

export const API = "/gallery-api/v1";

export type ApiFailure = Error & { status?: number; code?: string; problems?: import("./types").Problem[] };

export async function call<T = any>(method: string, path: string, data?: unknown, params: Record<string, unknown> = {}): Promise<T> {
  const u = new URL(API + path, location.href);
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.searchParams.set(k, String(v));
  const r = await fetch(u, {method, credentials: "same-origin",
    headers: data !== undefined ? {"Content-Type": "application/json"} : {},
    body: data !== undefined ? JSON.stringify(data) : undefined});
  const out = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(out.message || `HTTP ${r.status}`), out, {status: r.status});
  return out as T;
}

/** A rule in words: "tenant a or b and region has north". */
export function describe(rule: Rule): string {
  const parts: string[] = [];
  if (rule.tenants?.length) parts.push(`tenant ${rule.tenants.join(" or ")}`);
  if (rule.provider) parts.push(`provider ${rule.provider}`);
  for (const g of rule.grants || []) parts.push(`${g.dimension} has ${g.value}${g.exactly ? " (exactly)" : ""}`);
  return parts.join(" and ");
}
