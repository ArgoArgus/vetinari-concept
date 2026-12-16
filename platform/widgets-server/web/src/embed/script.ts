/** Where this script came from: the widget server it talks to, the page's default embed key (?key=), and the
 *  <script> element (its data-token-url / data-token). */

export const SCRIPT = new URL(import.meta.url);
export const BASE = SCRIPT.origin;
export const DEFAULT_KEY = SCRIPT.searchParams.get("key") || "";
export const SCRIPT_EL: HTMLScriptElement | undefined = [...document.querySelectorAll<HTMLScriptElement>("script[src]")]
  .find((s) => { try { return new URL(s.src, location.href).href === SCRIPT.href; } catch { return false; } });
