/** History (in the inspector's column): every version, to preview, publish again or bring back as the draft;
 *  archiving the dashboard. */

import {C, fill, h, pill, type Kid} from "../ui";
import {call} from "./api";
import {S} from "./state";
import type {EditorLayout, VersionInfo} from "./types";
import {save, select_} from "./edit";
import {render} from "./page";
import {changes} from "./publish";
import {changeList, confirmBox} from "./dialogs";
import {title2} from "./panels";

export function historyPanel(): Kid[] {
  const list = h("ul", {class: "m-0 grid list-none divide-y divide-outline p-0 dark:divide-outline-dark"}, h("li", {class: `py-2 ${C.note}`, text: "Loading…"}));
  call<{ versions: VersionInfo[] }>("GET", `/dashboards/${encodeURIComponent(S.name)}/history`).then((r) => {
    fill(list, ...r.versions.map((v) => h("li", {class: "grid gap-1 py-2.5"},
      h("div", {class: "flex items-center gap-2"}, h("b", {class: C.ink, text: `v${v.version}`}),
        h("span", {class: pill(v.status === "published" ? "ok" : v.status === "draft" ? "warn" : ""), text: v.status}),
        v.version === S.version ? h("span", {class: pill(), text: "open now"}) : null),
      h("div", {class: C.note, text: `${v.by} · ${(v.at || "").slice(0, 16)}${v.note ? ` · ${v.note}` : ""}`}),
      h("div", {class: "flex flex-wrap gap-2"},
        v.version !== S.version
          ? h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "Preview",
            title: "Look at this version as it was, without publishing or editing it", onclick: () => { void viewVersion(v); }}) : null,
        S.editor && v.status === "published" && v.version !== S.published?.version
          ? h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "Publish this again", onclick: () => republish(v)}) : null,
        S.editor && v.version !== S.version
          ? h("button", {type: "button", class: `${C.btn} ${C.small}`, text: v.status === "published" ? "Edit from this one" : "Bring back as the draft",
            title: "Make this version the draft again (published stays as it is until you publish)", onclick: () => { void bringBack(v); }}) : null))));
  }).catch((e: Error) => fill(list, h("li", {class: `py-2 ${C.err}`, text: e.message})));
  let armed = false;
  return [...title2("History", "Every version is kept, discarded drafts too. Publishing an earlier one again makes it the newest; any version can come back as the draft."),
    h("div", {}, h("button", {type: "button", class: `${C.ghost} ${C.small}`, text: "← Back to the dashboard", onclick: () => select_(null)})), list,
    S.editor ? h("div", {class: "mt-4"}, h("button", {type: "button", class: `${C.danger} ${C.small}`, text: "Archive this dashboard", onclick: async (e) => {
      if (!armed) { armed = true; e.currentTarget.textContent = "Click again to archive (embeds stop showing it)"; return; }
      await call("POST", `/dashboards/${encodeURIComponent(S.name)}/archive`);
      location.href = "/dashboards";
    }})) : null];
}

/** An earlier version in the preview, read-only (the banner over it says which, and what can be done with it). */
async function viewVersion(v: VersionInfo): Promise<void> {
  try {
    const got = await call<{ layout: EditorLayout }>("GET", `/dashboards/${encodeURIComponent(S.name)}`, undefined, {version: v.version});
    await save();
    S.viewing = {version: v.version, status: v.status, by: v.by, at: v.at, layout: got.layout};
    S.mode = "preview";
    S.sel = null;
    render();
  } catch (e) { confirmBox(`Couldn't open v${v.version}`, h("p", {text: (e as Error).message}), [["Close", null]]); }
}

const changeCount = (): string => { const n = changes().length; return `${n} unpublished change${n === 1 ? "" : "s"}`; };

/** Publish an earlier version again (a new version); an open draft is set aside, and the dialog says so. */
export function republish(v: VersionInfo): void {
  const open = S.status === "draft" && changes().length;
  confirmBox(`Publish v${v.version} again?`, [
    h("p", {text: `Embeds show v${v.version}'s layout again, as a new version.`}),
    open ? h("p", {text: `Your open draft (v${S.version}, ${changeCount()}) is set aside; History can bring it back.`}) : null],
  [["Cancel", null], ["Publish it again", async () => {
    await call("POST", `/dashboards/${encodeURIComponent(S.name)}/rollback`, {version: v.version});
    location.reload();
  }, "primary"]]);
}

/** Make an earlier version the draft again; an open draft is set aside first (asked). */
export async function bringBack(v: VersionInfo): Promise<void> {
  const open = S.status === "draft" && changes().length;
  const go = async () => {
    await save();
    await call("POST", `/dashboards/${encodeURIComponent(S.name)}/restore`, {version: v.version, base: S.version});
    location.reload();
  };
  if (!open) return go();
  const n = changes().length;
  confirmBox(`Make v${v.version} the draft?`, [
    h("p", {text: `Your open draft (v${S.version}) changes ${n} thing${n === 1 ? "" : "s"}:`}), changeList(),
    h("p", {class: C.note, text: "It is set aside, not deleted: History can bring it back."})],
  [["Cancel", null], [`Use v${v.version}`, go, "primary"]]);
}
