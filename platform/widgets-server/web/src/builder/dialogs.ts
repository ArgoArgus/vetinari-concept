/** Dialogs: a confirmation (with the error if its action fails), discarding the draft, the question on the first
 *  edit of a draft that was already open, and the keyboard shortcuts. */

import {C, fill, h, type Kid} from "../ui";
import {call} from "./api";
import {S, when} from "./state";
import {save} from "./edit";
import {changes} from "./publish";

export type Button = [label: string, run: (() => Promise<void> | void) | null, kind?: "primary" | "danger"];

/** A small dialog: a title, what it means, and buttons ([label, run, kind]; no run: it closes); Esc or a click
 *  outside cancels. A run that fails shows its error and can be tried again. */
export function confirmBox(title: string, body: Kid | Kid[], buttons: Button[]): HTMLDialogElement {
  const dlg: HTMLDialogElement = h("dialog", {class: `tw m-auto w-[min(480px,calc(100vw-32px))] rounded-lg border ${C.line} bg-surface p-0 text-sm ${C.ink} shadow-2xl backdrop:bg-black/50 dark:bg-surface-dark-alt`,
    onclose: () => dlg.remove(), onclick: (e) => { if ((e.target as Element) === dlg) dlg.close(); }});
  const err = h("p", {class: `${C.err} empty:hidden`});
  fill(dlg,
    h("div", {class: `border-b ${C.line} px-5 py-3`}, h("h2", {class: C.h2, text: title})),
    h("div", {class: "grid gap-2 px-5 py-4"}, ...(Array.isArray(body) ? body : [body]), err),
    h("div", {class: `flex flex-wrap justify-end gap-2 border-t ${C.line} px-5 py-3`},
      ...buttons.map(([label, run, kind]) => h("button", {type: "button", class: kind === "primary" ? C.primary : kind === "danger" ? C.danger : C.btn,
        text: label, onclick: async (e) => {
          if (!run) { dlg.close(); return; }
          const btn = e.currentTarget;      // (gone from the event after an await)
          btn.disabled = true;
          err.textContent = "";
          try { await run(); dlg.close(); } catch (x) { err.textContent = (x as Error).message; btn.disabled = false; }
        }}))));
  document.body.append(dlg);
  dlg.showModal();
  return dlg;
}

/** What the draft changes, as a list (8 at most). */
export const changeList = (): HTMLElement => {
  const all = changes();
  return h("ul", {class: `m-0 list-disc pl-5 ${C.muted}`}, ...all.slice(0, 8).map((c) => h("li", {text: c})),
    all.length > 8 ? h("li", {text: `and ${all.length - 8} more`}) : null);
};

const things = (n: number): string => `${n} thing${n === 1 ? "" : "s"}`;

/** Discard the draft: set aside (kept as 'discarded'; History brings it back), back to the published version. */
export function confirmDiscard(): void {
  confirmBox("Discard the draft?", [
    h("p", {text: `Draft v${S.version} changes ${things(changes().length)} from published v${S.published?.version}:`}),
    changeList(),
    h("p", {class: C.note, text: "It is set aside, not deleted: History can bring it back."})],
  [["Keep editing", null], ["Discard draft", async () => {
    await save();
    await call("POST", `/dashboards/${encodeURIComponent(S.name)}/discard`, {base: S.version});
    location.reload();
  }, "danger"]]);
}

/** The first edit of a draft that was already open: continue it (goOn makes the edit), or start again from what
 *  is published. */
export function askDraft(goOn: () => void): void {
  const d = S.draftInfo;
  if (!d) { goOn(); return; }
  confirmBox("This dashboard has an unpublished draft", [
    h("p", {text: `Draft v${d.version}${d.by ? ` by ${d.by}` : ""}${d.at ? `, saved ${when(d.at)}` : ""}, changes ${things(changes().length)} from published v${S.published?.version}:`}),
    changeList(),
    h("p", {class: C.note, text: "Continue it, or start again from what is published (the draft is set aside: History can bring it back)."})],
  [["Start from published", async () => {
    await call("POST", `/dashboards/${encodeURIComponent(S.name)}/discard`, {base: S.version});
    location.reload();
  }], ["Continue the draft", async () => { goOn(); }, "primary"]]);
}

/** The keyboard shortcuts, in a dialog (? or the toolbar's ?). */
const SHORTCUTS: [string, [string[], string][]][] = [
  ["Editing", [
    [["Delete", "Backspace"], "Remove the selected item"],
    [["Ctrl", "D"], "Duplicate it (beside it, or after it in a drawer)"],
    [["←", "↑", "→", "↓"], "Move it a column or a row (canvas)"],
    [["Shift", "+ arrows"], "Move it 4 at a time"],
    [["Ctrl", "Z"], "Undo"],
    [["Ctrl", "Shift", "Z"], "Redo (also Ctrl+Y)"],
    [["Esc"], "Deselect (the dashboard's settings show)"],
  ]],
  ["Dragging on the canvas", [
    [["drag"], "Move; the corner resizes. Edges and centres snap to other items and the canvas (orange lines)"],
    [["Alt", "while dragging"], "No snapping"],
  ]],
  ["The page", [
    [["["], "Fold or open the palette"],
    [["]"], "Fold or open the settings"],
    [["?"], "These shortcuts"],
    [["/"], "Search the widgets"],
  ]],
];

export function openShortcuts(): void {
  if (document.querySelector("dialog[open]")) return;
  const kbd = (k: string) => h("kbd", {class: `rounded border ${C.line} bg-surface-alt px-1.5 py-0.5 font-mono text-[11px] ${C.ink} dark:bg-surface-dark`, text: k});
  const dlg: HTMLDialogElement = h("dialog", {class: `tw m-auto w-[min(520px,calc(100vw-32px))] rounded-lg border ${C.line} bg-surface p-0 text-sm ${C.ink} shadow-2xl backdrop:bg-black/50 dark:bg-surface-dark-alt`,
    onclose: () => dlg.remove(), onclick: (e) => { if ((e.target as Element) === dlg) dlg.close(); }},
  h("div", {class: `flex items-center justify-between gap-3 border-b ${C.line} px-5 py-3`},
    h("h2", {class: C.h2, text: "Keyboard shortcuts"}),
    h("button", {type: "button", class: C.icon, text: "✕", "aria-label": "Close", onclick: () => dlg.close()})),
  h("div", {class: "grid max-h-[70vh] gap-5 overflow-y-auto px-5 py-4"},
    ...SHORTCUTS.map(([group, rows]) => h("div", {class: "grid gap-2"},
      h("div", {class: `text-[11px] font-semibold uppercase tracking-wider ${C.muted}`, text: group}),
      h("dl", {class: "m-0 grid grid-cols-[180px_1fr] items-baseline gap-x-4 gap-y-1.5"},
        ...rows.flatMap(([ks, what]) => [h("dt", {class: "flex flex-wrap gap-1"}, ...ks.map(kbd)), h("dd", {class: "m-0", text: what})])))),
    h("p", {class: C.note, text: "On a Mac, Cmd works where Ctrl is written. Shortcuts wait while you type in a field."})));
  document.body.append(dlg);
  dlg.showModal();
}
