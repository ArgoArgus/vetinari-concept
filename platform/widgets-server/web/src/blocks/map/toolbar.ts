/** Map actions: a floating toolbar at the top centre, icon buttons with tooltips (as in M360's own map toolbar; what
 *  each does is in its tooltip and accessible name), the active tool underlined in the brand colour; and the hint
 *  under it while a tool is on. */

// Heroicons (outline).
export const ICONS = {
  draw: "m16.862 4.487 1.687-1.688a1.875 1.875 0 1 1 2.652 2.652L10.582 16.07a4.5 4.5 0 0 1-1.897 1.13L6 18l.8-2.685a4.5 4.5 0 0 1 1.13-1.897l8.932-8.931Zm0 0L19.5 7.125M18 14v4.75A2.25 2.25 0 0 1 15.75 21H5.25A2.25 2.25 0 0 1 3 18.75V8.25A2.25 2.25 0 0 1 5.25 6H10",
  clear: "m14.74 9-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 0 1-2.244 2.077H8.084a2.25 2.25 0 0 1-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 0 0-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 0 1 3.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 0 0-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 0 0-7.5 0",
  home: "m2.25 12 8.954-8.955c.44-.439 1.152-.439 1.591 0L21.75 12M4.5 9.75v10.125c0 .621.504 1.125 1.125 1.125H9.75v-4.875c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125V21h4.125c.621 0 1.125-.504 1.125-1.125V9.75M8.25 21h8.25",
};
export function tool(icon: string, title: string, onclick: () => void): HTMLButtonElement {
  const btn = document.createElement("button");
  btn.type = "button"; btn.title = title; btn.setAttribute("aria-label", title);
  btn.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="${icon}"/></svg>`;
  btn.onclick = onclick;
  return btn;
}

export function group(...buttons: HTMLElement[]): HTMLDivElement {
  const g = document.createElement("div");
  g.className = "pg-tool-group";
  g.append(...buttons);
  return g;
}

/** The toolbar and its hint (empty and hidden until a tool says something). */
export function toolbar(): { nav: HTMLElement; hint: HTMLDivElement } {
  const nav = document.createElement("nav");
  nav.className = "pg-toolbar";
  nav.setAttribute("aria-label", "Map actions");
  const hint = document.createElement("div");
  hint.className = "pg-toolbar-hint";
  hint.hidden = true;
  return {nav, hint};
}
