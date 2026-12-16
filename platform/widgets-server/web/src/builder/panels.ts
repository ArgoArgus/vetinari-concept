/** Pieces the palette and the inspector are made of: a heading, a foldable section, a title, two side by side. */

import {C, asList, h, type Kid} from "../ui";
import {S} from "./state";

export const heading = (text: string): HTMLElement => h("div", {class: C.section, text});

/** A collapsible section of the inspector; S.closed remembers which are folded. */
export function section(key: string, title: string, ...kids: Kid[]): HTMLDetailsElement {
  const d = h("details", {class: `group/s border-t ${C.line} pt-3 first:border-t-0 first:pt-0`, open: !S.closed.has(key) ? true : null},
    h("summary", {class: `flex cursor-pointer list-none items-center justify-between py-1 text-[11px] font-semibold uppercase tracking-wider ${C.muted}
      hover:text-on-surface-strong dark:hover:text-on-surface-dark-strong [&::-webkit-details-marker]:hidden`},
    h("span", {text: title}), h("span", {class: "transition-transform group-open/s:rotate-90", text: "›"})),
    h("div", {class: "mt-2 grid grid-cols-[minmax(0,1fr)] gap-3"}, ...kids));
  d.addEventListener("toggle", () => { if (d.open) S.closed.delete(key); else S.closed.add(key); });
  return d;
}

export const title2 = (text: string, sub?: Kid | Kid[]): Kid[] =>
  [h("h2", {class: C.h2, text}), sub ? h("p", {class: `-mt-2 ${C.note}`}, ...asList(sub)) : null];
export const two = (...kids: Kid[]): HTMLElement => h("div", {class: "grid grid-cols-2 gap-2"}, ...kids);
