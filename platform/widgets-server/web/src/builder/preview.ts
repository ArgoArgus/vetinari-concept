/** The preview: the dashboard itself (<pg-dashboard> given the layout as data), as staff or as a tenant would
 *  see it; with a banner when it is an earlier version from History. */

import {C, fill, h} from "../ui";
import {API, call} from "./api";
import {S, when} from "./state";
import {render} from "./page";
import {bringBack, republish} from "./history";

type DashboardElement = HTMLElement & { setDashboard(dash: unknown): void };

export async function renderPreview(stage: HTMLElement, fw: number, fh: number, {note: withNote = true} = {}): Promise<void> {
  const width = Math.min(fw, Math.max(320, stage.clientWidth - 34));
  const room = stage.classList.contains("js-derived") ? document.getElementById("b-stage")!.clientHeight - stage.offsetTop - 24
    : stage.clientHeight - 60;
  fh = Math.min(fh, Math.max(320, room));
  const el = h("pg-dashboard", {api: API, device: S.device, class: "block h-full [--pg-font:var(--font-sans)] [--pg-accent:var(--color-cprimary)] [--pg-radius:8px]",
    params: S.tenant ? JSON.stringify({_tenant: S.tenant, _dash: S.name}) : null}) as DashboardElement;
  const wrap = h("div", {class: `mx-auto overflow-hidden rounded-md border ${C.line} shadow-sm`, style: `width:${width}px;height:${fh}px`}, el);
  const note = h("p", {class: `mb-2 ${C.note}`, text: S.tenant
    ? `As ${S.tenants.find((t) => t.tenant === S.tenant)?.name || S.tenant} would see it if it were assigned to them (their own data only).`
    : "As staff see it: no tenant, every row."});
  const v = S.viewing;     // an earlier version from History, looked at without publishing or editing it
  const banner = v ? h("div", {class: "mb-2 flex flex-wrap items-center gap-2 rounded-radius border border-cdeepOrange/60 bg-cdeepOrange/10 px-3 py-2"},
    h("span", {class: `text-xs ${C.ink}`}, h("b", {text: `Looking at v${v.version}`}),
      ` · ${v.status}${v.by ? ` by ${v.by}` : ""}${v.at ? `, ${when(v.at)}` : ""} · read-only: nothing is published or changed`),
    h("span", {class: "ml-auto flex flex-wrap gap-2"},
      h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "Back to the draft", onclick: () => { S.viewing = null; render(); }}),
      S.editor && v.status === "published" && v.version !== S.published?.version
        ? h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "Publish this again", onclick: () => republish(v)}) : null,
      S.editor ? h("button", {type: "button", class: `${C.btn} ${C.small}`, text: v.status === "published" ? "Edit from this one" : "Bring back as the draft",
        onclick: () => { void bringBack(v); }}) : null)) : null;
  fill(stage, banner, withNote ? note : null, wrap);
  try {
    const dash = await call("POST", "/dashboards/preview", v ? v.layout : S.layout, {_tenant: S.tenant || null});
    await customElements.whenDefined("pg-dashboard");
    el.setDashboard(dash);
  } catch (e) { fill(wrap, h("p", {class: `p-4 ${C.err}`, text: (e as Error).message})); }
}
