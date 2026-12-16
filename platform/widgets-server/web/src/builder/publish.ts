/** Publishing: what the draft changes against the published version (in words), the problems (errors stop it), a
 *  note for the history, then publish (a modal). */

import {C, clone, field, fill, h, input} from "../ui";
import {call, type ApiFailure} from "./api";
import {DEVICES, S, findItem, itemTitle} from "./state";
import {changes as diff} from "./changes";
import type {Device, Problem} from "./types";
import {save, select_} from "./edit";
import {render, status} from "./page";
import {renderInspector} from "./inspector";
import {problemPlace} from "./problems";

/** What the draft changes against the published version, in words (empty: nothing). */
export const changes = (): string[] => diff(S.publishedLayout, S.layout, itemTitle);

/** The publish dialog: what changes, the problems (errors stop it), a note. */
export async function openPublish(): Promise<void> {
  if (!S.editor) return;
  await save();
  const all = changes(), errors = S.problems.filter((p) => p.level === "error"), warnings = S.problems.filter((p) => p.level !== "error");
  const published = S.published;
  const nothing = !!published && !all.length;
  const note = input({placeholder: "What changed (optional: History shows it)", "aria-label": "Note"});
  const err = h("p", {class: `${C.err} empty:hidden`});
  const dlg: HTMLDialogElement = h("dialog", {class: `tw m-auto w-[min(560px,calc(100vw-32px))] rounded-lg border ${C.line} bg-surface p-0 text-sm ${C.ink} shadow-2xl backdrop:bg-black/50 dark:bg-surface-dark-alt`,
    onclose: () => dlg.remove()});
  const problem = (p: Problem) => {
    const at = problemPlace(p.where);
    const id = at.id;
    const go = id ? () => {
      dlg.close();
      S.mode = "edit";
      if (at.dev && (DEVICES as string[]).includes(at.dev)) S.device = at.dev as Device;
      render();
      if (findItem(id)) select_({kind: "item", id});
    } : null;
    return h(go ? "button" : "div", {type: go ? "button" : null, onclick: go, title: go ? "Show it in the builder" : null,
      class: `w-full rounded-radius border-l-[3px] px-2.5 py-1.5 text-left text-xs ${C.ink} ${p.level === "error" ? "border-danger bg-danger/10" : "border-cdeepOrange bg-cdeepOrange/10"} ${go ? "cursor-pointer hover:brightness-110" : ""}`},
    h("span", {class: `mb-0.5 block text-[11px] font-semibold ${C.muted}`, text: at.label}), p.message);
  };
  const block = (title: string, ...kids: (Node | null)[]) => h("div", {class: "grid gap-1.5"},
    h("div", {class: `text-[11px] font-semibold uppercase tracking-wider ${C.muted}`, text: title}), ...kids);
  const publish = h("button", {type: "button", class: C.primary, text: `Publish v${S.version}`,
    disabled: errors.length || nothing ? true : null, onclick: async () => {
      err.textContent = "";
      publish.disabled = true;
      try {
        const r = await call<{ version: number; problems: Problem[] }>("POST", `/dashboards/${encodeURIComponent(S.name)}/publish`,
          {version: S.version, note: note.value});
        S.published = {version: r.version, note: note.value};
        S.publishedLayout = clone(S.layout);
        S.status = "published";
        S.problems = r.problems;
        dlg.close();
        status();
        renderInspector();
      } catch (x) {
        const f = x as ApiFailure;
        if (f.problems) { S.problems = f.problems; renderInspector(); }
        err.textContent = f.message;
        publish.disabled = false;
      }
    }});
  fill(dlg,
    h("div", {class: `flex items-center justify-between gap-3 border-b ${C.line} px-5 py-3`},
      h("h2", {class: C.h2, text: `Publish ${S.layout.title || S.name}`}),
      h("button", {type: "button", class: C.icon, text: "✕", "aria-label": "Close", onclick: () => dlg.close()})),
    h("div", {class: "grid max-h-[65vh] gap-5 overflow-y-auto px-5 py-4"},
      h("p", {class: C.note, text: published
        ? `Now published: v${published.version}. Embeds show the new version within a minute; it's checked against the widgets on main first.`
        : "Its first version: embeds that list it show it within a minute (to tenants once a rule matches them)."}),
      !published ? null : block(nothing ? "Changes" : `Changes since v${published.version} · ${all.length}`,
        nothing ? h("p", {class: C.note, text: "None: the draft is what is published."})
          : h("ul", {class: "m-0 grid list-disc gap-1 pl-5 text-[13px]"}, ...all.map((c) => h("li", {text: c})))),
      errors.length ? block(`Errors · ${errors.length} · fix these to publish`, ...errors.map(problem)) : null,
      warnings.length ? block(`Warnings · ${warnings.length}`, ...warnings.map(problem)) : null,
      !errors.length && !warnings.length ? h("p", {class: "text-xs text-success", text: "No problems found."}) : null,
      nothing || errors.length ? null : field("Note for the history", note), err),
    h("div", {class: `flex justify-end gap-2 border-t ${C.line} px-5 py-3`},
      h("button", {type: "button", class: C.ghost, text: nothing || errors.length ? "Close" : "Cancel", onclick: () => dlg.close()}), publish));
  document.body.append(dlg);
  dlg.showModal();
  if (!nothing && !errors.length) note.focus();
}
