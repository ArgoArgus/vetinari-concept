/** The draft's problems (from the server's checks): where each is, in words, and the list under the inspector
 *  (this item's first; a click selects the item it's about). */

import {C, fill, h} from "../ui";
import {S, findItem} from "./state";
import type {Problem} from "./types";
import {select_} from "./edit";
import {section} from "./panels";

/** Where a problem is, in words, and the item it's about (to select it): "layouts.desktop.right/location.card.params.x"
 *  is the item "card" in the right drawer's state "location" on desktop. */
export function problemPlace(where: string | undefined): { label: string; id?: string | null; dev?: string } {
  const [root, dev, spot, id] = (where || "").split(".");
  if (root !== "layouts" || !spot) return {label: where || "the dashboard"};
  const place = spot === "canvas" ? "on the canvas" : spot === "top" ? "in the top bar" : spot.includes("/") ? `in the ${spot.split("/")[0]} drawer's state "${spot.split("/")[1]}"`
    : `the ${spot} drawer`;
  return {id: id && !id.startsWith("params") ? id : null, dev,
    label: `${id && spot !== "left" && spot !== "right" ? `${id} ` : ""}${place}${dev && dev !== "desktop" ? ` (${dev})` : ""}`};
}

export function renderProblems(): void {
  const box = document.getElementById("b-problems");
  if (!box) return;
  const card = (p: Problem) => {
    const at = problemPlace(p.where);
    const id = at.id;
    const go = id && at.dev === S.device && findItem(id) ? () => select_({kind: "item", id}) : null;
    return h(go ? "button" : "div", {type: go ? "button" : null, onclick: go,
      class: `w-full rounded-radius border-l-[3px] px-2.5 py-1.5 text-left text-xs ${C.ink}
        ${p.level === "warning" ? "border-cdeepOrange bg-cdeepOrange/10" : "border-danger bg-danger/10"} ${go ? "cursor-pointer hover:brightness-110" : ""}`},
    h("span", {class: `mb-0.5 block text-[11px] font-semibold ${C.muted}`, text: at.label}), p.message);
  };
  if (!S.problems.length) { fill(box); return; }
  const sel = S.sel;
  const mine = sel?.kind === "item" ? S.problems.filter((p) => problemPlace(p.where).id === sel.id) : [];
  const rest = S.problems.filter((p) => !mine.includes(p));
  const errors = S.problems.filter((p) => p.level === "error").length, warnings = S.problems.length - errors;
  const count = [errors ? `${errors} error${errors > 1 ? "s" : ""}` : "", warnings ? `${warnings} warning${warnings > 1 ? "s" : ""}` : ""].filter(Boolean).join(", ");
  fill(box,
    mine.length ? section("p-mine", "This item's problems", ...mine.map(card)) : null,
    rest.length ? section(sel?.kind === "item" ? "p-rest-item" : "p-rest", mine.length ? `Elsewhere · ${rest.length}` : `Problems · ${count}`,
      ...rest.map(card)) : null);
}
