/** The list page (/dashboards): every dashboard (who sees it, what is published, problems), and a new one (blank
 *  or a copy) for dashboard editors. */

import {C, fill, field, h, input, option, pager, pill, select} from "../ui";
import {call} from "./api";
import type {Problem} from "./types";

interface Row {
  name: string; title: string; description?: string; audience: "tenant" | "internal";
  published: { version: number; at?: string } | null; latest?: { version: number; status: string } | null;
  problems?: Problem[]; assignments: { describe?: string }[];
}

export async function listPage(): Promise<void> {
  const tbody = document.querySelector<HTMLElement>("#b-list tbody")!;
  const cell = (cls = "") => `px-3 py-2 align-top ${cls}`;
  let who: { editor: boolean }, data: { dashboards: Row[] };
  try { [who, data] = await Promise.all([call<{ editor: boolean }>("GET", "/whoami"), call<{ dashboards: Row[] }>("GET", "/dashboards")]); }
  catch (e) { fill(tbody, h("tr", {}, h("td", {colspan: 6, class: cell(C.err), text: (e as Error).message}))); return; }
  const list = data.dashboards;
  const rows = list.map((d) => {
    const errors = (d.problems || []).filter((p) => p.level === "error").length;
    const draft = d.latest && d.latest.status === "draft" ? `v${d.latest.version}` : "—";
    return h("tr", {class: `border-b ${C.line} hover:bg-surface-alt dark:hover:bg-surface-dark-alt`},
      h("td", {class: cell()},
        h("div", {class: "flex flex-wrap items-baseline gap-x-2"},
          h("a", {href: `/d/${encodeURIComponent(d.name)}`, class: `font-semibold ${C.ink} hover:text-cprimary-500 dark:hover:text-cprimary`, text: d.title}),
          h("code", {class: C.code, text: d.name})),
        d.description ? h("p", {class: `mt-0.5 line-clamp-1 max-w-xl ${C.note}`, text: d.description, title: d.description}) : null),
      h("td", {class: cell()}, h("span", {class: pill(d.audience === "tenant" ? "ok" : ""), text: d.audience === "tenant" ? "tenants" : "internal"})),
      h("td", {class: cell(C.ink), text: d.published ? `v${d.published.version} · ${(d.published.at || "").slice(0, 16)}` : "not yet"}),
      h("td", {class: cell(C.ink), text: draft}),
      h("td", {class: cell("text-xs")}, d.audience === "internal" ? h("span", {class: C.muted, text: "internal embeds that list it"})
        : d.assignments.length ? d.assignments.map((a) => h("div", {class: C.ink, text: a.describe})) : h("span", {class: C.muted, text: "nobody yet (no rules)"})),
      h("td", {class: cell()}, h("span", {class: pill(errors ? "bad" : "ok"), text: errors ? `${errors} error${errors > 1 ? "s" : ""}` : "none"})));
  });
  // 10 a page
  const PAGE = 10, nav = h("div");
  tbody.closest("table")!.after(nav);
  const draw = (page: number): void => {
    fill(tbody, ...(rows.length ? rows.slice(page * PAGE, (page + 1) * PAGE)
      : [h("tr", {}, h("td", {colspan: 6, class: cell(C.muted), text: "No dashboards yet."}))]));
    fill(nav, pager(rows.length, PAGE, page, draw));
  };
  draw(0);
  const box = document.getElementById("b-new")!;
  if (!who.editor) {
    fill(box, h("p", {class: C.note, text: "Building dashboards is for dashboard editors (ask an admin: playgroundctl dashboard-editor <you>)."}));
    return;
  }
  const name = input({placeholder: "e.g. market-explorer", pattern: "[a-z][a-z0-9-]{1,62}", required: true,
    title: "Lowercase letters, digits and dashes, starting with a letter"});
  const title = input({placeholder: "e.g. Market Explorer"});
  const audience = select({}, option("tenant", "Tenants (customers' pages)"), option("internal", "Internal (the team's tools)"));
  const from = select({}, option("", "Blank"), ...list.map((d) => option(d.name, `A copy of ${d.title}`)));
  const err = h("p", {class: `${C.err} empty:hidden sm:col-span-5`});
  const form = h("form", {class: `grid gap-3 rounded-lg border ${C.line} bg-surface p-4 dark:bg-surface-dark-alt sm:grid-cols-[1fr_1fr_1fr_1fr_auto] sm:items-end`,
    onsubmit: async (e) => {
      e.preventDefault();
      err.textContent = "";
      try {
        await call("POST", "/dashboards", {name: name.value.trim(), title: title.value.trim() || null,
          audience: audience.value, from: from.value || null});
        location.href = `/d/${encodeURIComponent(name.value.trim())}`;
      } catch (x) { err.textContent = (x as Error).message; }
    }},
  field("Name (in the URL and the embed)", name), field("Title", title), field("For", audience), field("Start from", from),
  h("button", {class: C.primary, type: "submit", text: "New dashboard"}), err);
  fill(box, form);
}
