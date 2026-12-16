/** Publishing: what the draft changes against the published version (in words), the problems (errors stop it), a
 *  note for the history, then publish (a modal). */

import {C, clone, field, fill, h, input} from "../ui";
import {call, type ApiFailure} from "./api";
import {DEVICES, S, findItem, itemsOf, itemTitle, type Placed} from "./state";
import type {Device, EditorDeviceLayout, EditorLayout, Problem} from "./types";
import {save, select_} from "./edit";
import {render, status} from "./page";
import {renderInspector} from "./inspector";
import {problemPlace} from "./problems";

/** What the draft changes against the published version, in words (empty: nothing). */
export function changes(a: EditorLayout | null = S.publishedLayout, b: EditorLayout | null = S.layout): string[] {
  if (!a) return b ? ["The first version"] : [];
  if (!b || JSON.stringify(a) === JSON.stringify(b)) return [];
  const out: string[] = [];
  const same = (x: unknown, y: unknown) => JSON.stringify(x ?? null) === JSON.stringify(y ?? null);
  for (const [k, label] of [["title", "Title"], ["description", "Description"], ["audience", "Who it's for"]] as const)
    if (!same(a[k], b[k])) out.push(`${label} changed`);
  const fa = new Map((a.filters || []).map((f) => [f.id, f])), fb = new Map((b.filters || []).map((f) => [f.id, f]));
  for (const [id, f] of fb) if (!fa.has(id)) out.push(`Filter "${f.label || id}" added`); else if (!same(fa.get(id), f)) out.push(`Filter "${f.label || id}" changed`);
  for (const [id, f] of fa) if (!fb.has(id)) out.push(`Filter "${f.label || id}" removed`);
  const where = (w: string) => (w === "canvas" ? "the canvas" : w === "top" ? "the top bar" : `the ${w.split("/")[0]} drawer (${w.split("/")[1]})`);
  type Spec = Placed["spec"] & { x?: number; y?: number; w?: number };
  const box = (sp: Spec) => [sp.x, sp.y, sp.w, sp.h, sp.z];
  const rest = (sp: Spec) => ({...sp, x: 0, y: 0, w: 0, h: 0, z: 0});
  for (const dev of DEVICES) {
    const la = a.layouts?.[dev], lb = b.layouts?.[dev];
    if (same(la, lb)) continue;
    const D = dev[0].toUpperCase() + dev.slice(1);
    if (!lb || lb.derived_from) { out.push(`${D} follows the desktop layout again`); continue; }
    if (!la || la.derived_from) { out.push(`${D} laid out by hand`); continue; }
    const ia = new Map(itemsOf(la).map((i) => [i.spec.id, i])), ib = new Map(itemsOf(lb).map((i) => [i.spec.id, i]));
    for (const [id, i] of ib) {
      const o = ia.get(id), name = itemTitle(i.spec);
      if (!o) { out.push(`${D}: ${name} added to ${where(i.where)}`); continue; }
      if (o.where !== i.where) out.push(`${D}: ${name} moved to ${where(i.where)}`);
      else if (!same(box(o.spec), box(i.spec))) out.push(`${D}: ${name} moved or resized`);
      if (!same(rest(o.spec), rest(i.spec))) out.push(`${D}: ${name}'s settings changed`);
    }
    for (const [id, i] of ia) if (!ib.has(id)) out.push(`${D}: ${itemTitle(i.spec)} removed from ${where(i.where)}`);
    // the regions themselves (their items are counted above)
    const shell = (l: EditorDeviceLayout, side: "left" | "right") => {
      const dr = l[side];
      return dr ? {...dr, states: (dr.states || []).map((st) => ({...st, items: null}))} : null;
    };
    if (!la.top && lb.top) out.push(`${D}: Top bar added`);
    else if (la.top && !lb.top) out.push(`${D}: Top bar removed`);
    for (const side of ["left", "right"] as const) {
      const sa = shell(la, side), sb = shell(lb, side);
      const label = `${side[0].toUpperCase() + side.slice(1)} drawer`;
      if (!sa && sb) out.push(`${D}: ${label} added`);
      else if (sa && !sb) out.push(`${D}: ${label} removed`);
      else if (sa && sb && !same(sa, sb)) {
        const was = out.length;
        if ((sa.mode || "overlay") !== (sb.mode || "overlay")) out.push(`${D}: ${label} now ${sb.mode === "push" ? "beside" : "over"} the canvas`);
        if ((sa.width || 380) !== (sb.width || 380)) out.push(`${D}: ${label} ${sa.width || 380}px → ${sb.width || 380}px wide`);
        if ((sa.open !== false) !== (sb.open !== false)) out.push(`${D}: ${label} ${sb.open === false ? "closed" : "open"} at first`);
        const sta = new Map(sa.states.map((x) => [x.id, x])), stb = new Map(sb.states.map((x) => [x.id, x]));
        for (const [id, st] of stb) if (!sta.has(id)) out.push(`${D}: ${label} state "${st.title || id}" added`);
          else if (!same(sta.get(id), st)) out.push(`${D}: ${label} state "${st.title || id}" changed (its title or when it shows)`);
        for (const [id, st] of sta) if (!stb.has(id)) out.push(`${D}: ${label} state "${st.title || id}" removed`);
        if (out.length === was) out.push(`${D}: ${label}'s states reordered`);
      }
    }
  }
  return out.length ? [...new Set(out)] : ["Other changes (order)"];
}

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
