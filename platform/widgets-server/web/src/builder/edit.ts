/** Changing the layout: every edit goes through change() (undo keeps what it was), and the draft saves a moment
 *  after the last one. */

import {clone} from "../ui";
import {call} from "./api";
import {GRID, S, UNDO_LIMIT, findItem, lay, newId} from "./state";
import type {CanvasItem, EditorLayout, Problem, Sel} from "./types";
import {render, status} from "./page";
import {renderStage} from "./stage";
import {renderInspector} from "./inspector";
import {renderProblems} from "./problems";
import {askDraft} from "./dialogs";

/** Select something (null: the dashboard's settings) and show it. */
export function select_(sel: Sel | null): void { S.sel = sel; renderStage(); renderInspector(); }

/** Change the layout: redraw, and save the draft a moment later (undo keeps what it was). `before`: the layout
 *  before a change already made (a drag moves the box as it goes). */
export function change(fn: () => void, {redraw = true, before = null}: { redraw?: boolean; before?: EditorLayout | null } = {}): void {
  if (!S.editor) return;
  // The first edit of a draft that was there when the page opened: continue it, or start from what is published?
  if (S.askDraft) {
    S.askDraft = false;
    askDraft(() => change(fn, {redraw, before}));
    if (before) { S.layout = clone(before); render(); }    // a drag already moved the box: put it back meanwhile
    return;
  }
  const was = before || clone(S.layout);
  fn();
  if (JSON.stringify(was) === JSON.stringify(S.layout)) { if (redraw) render(); return; }   // nothing changed
  S.undo.push(was);
  if (S.undo.length > UNDO_LIMIT) S.undo.shift();
  S.redo = [];
  dirty(redraw);
}

function dirty(redraw = true): void {
  if (redraw) render();
  clearTimeout(S.saveTimer);
  S.saving = "unsaved";
  status();
  S.saveTimer = setTimeout(() => { void save(); }, 900);
}

/** Undo or redo the last change (the draft saves again after). */
export function undoRedo(back: boolean): void {
  const from = back ? S.undo : S.redo, to = back ? S.redo : S.undo;
  if (!S.editor) return;
  const next = from.pop();
  if (!next) return;
  to.push(clone(S.layout));
  S.layout = next;
  if (S.sel?.kind === "item" && !findItem(S.sel.id)) S.sel = null;
  dirty();
}

/** Remove an item wherever it is (the canvas or a drawer state). */
export function removeItem(id: string): void {
  change(() => {
    const L = lay();
    L.canvas = (L.canvas || []).filter((c) => c.id !== id);
    if (L.top) L.top.items = (L.top.items || []).filter((c) => c.id !== id);
    for (const side of ["left", "right"] as const) for (const st of L[side]?.states || []) st.items = (st.items || []).filter((c) => c.id !== id);
    if (S.sel?.kind === "item" && S.sel.id === id) S.sel = null;
  });
}

/** A copy of the selected item next to it (canvas: two columns right and two rows down; a drawer: after it). */
export function duplicate(id: string): void {
  const found = findItem(id);
  if (!found) return;
  change(() => {
    const copy = {...clone(found.spec), id: newId(found.spec.widget || "filters")};
    const L = lay();
    if (found.where === "canvas") {
      const c = copy as CanvasItem;
      c.x = Math.min(GRID - c.w, c.x + 2);
      if (typeof c.y === "number") c.y += 2;
      c.z = Math.max(0, ...(L.canvas || []).map((o) => o.z || 0)) + 1;
      (L.canvas ||= []).push(c);
    } else if (found.where === "top") {
      const items = (L.top ||= {}).items ||= [];
      items.splice(items.indexOf(found.spec) + 1, 0, copy);
    } else {
      const [side, sid] = found.where.split("/") as ["left" | "right", string];
      const st = L[side]?.states.find((x) => x.id === sid);
      if (st) (st.items ||= []).splice(st.items.indexOf(found.spec) + 1, 0, copy);
    }
    S.sel = {kind: "item", id: copy.id};
  });
}

/** Save the draft now (if there are unsaved changes). */
export async function save(): Promise<void> {
  clearTimeout(S.saveTimer);
  if (S.saving !== "unsaved") return;
  S.saving = "saving";
  status();
  try {
    const r = await call<{ version: number; problems: Problem[] }>("PUT", `/dashboards/${encodeURIComponent(S.name)}/draft`,
      {layout: S.layout, base: S.version});
    S.version = r.version;
    S.status = "draft";
    S.problems = r.problems;
    S.saving = "saved";
  } catch (e) {
    S.saving = `error: ${(e as Error).message}`;
  }
  status();
  renderProblems();
}
