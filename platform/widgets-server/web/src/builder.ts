// @ts-nocheck -- moved from static/*.js as it was (step 1 of docs/web-plan.md); typed module by module next
// The dashboard builder (gallery → Dashboards; docs/dashboards-plan.md). Two pages:
// - /dashboards: every dashboard, and a new one (blank, or a copy).
// - /d/<name>: a palette of widgets, a canvas per device type (drag, move and resize on a grid of 48 columns and
//   8px rows), left/right drawers and their states, an inspector for what is selected, a live preview (as a
//   tenant), autosaved drafts, publishing (checked against main), history and roll back, and who sees it (rules).
// Dashboard editors (Keycloak dashboard-editors or playground-admins) change things; other staff look.
//
// Styling: Tailwind (styles/app.css, M360's theme), as utility classes on the elements made here. The controls
// that repeat share the class strings in C (static/ui.js, with the gallery). Elements the code looks up carry js-*
// classes.

import {C, pill, h, clone, fill, asList, input, select, option, field} from "./ui";

const API = "/gallery-api/v1";
const GRID = 48, ROW = 8;
const FRAME = {desktop: [1280, 720], tablet: [820, 1000], phone: [390, 760]};
const DEVICES = ["desktop", "tablet", "phone"];
const body = document.body;

async function call(method, path, data, params = {}) {
  const u = new URL(API + path, location.href);
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.searchParams.set(k, v);
  const r = await fetch(u, {method, credentials: "same-origin",
    headers: data !== undefined ? {"Content-Type": "application/json"} : {},
    body: data !== undefined ? JSON.stringify(data) : undefined});
  const out = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(out.message || `HTTP ${r.status}`), out, {status: r.status});
  return out;
}

function describe(rule) {
  const parts = [];
  if (rule.tenants?.length) parts.push(`tenant ${rule.tenants.join(" or ")}`);
  if (rule.provider) parts.push(`provider ${rule.provider}`);
  for (const g of rule.grants || []) parts.push(`${g.dimension} has ${g.value}${g.exactly ? " (exactly)" : ""}`);
  return parts.join(" and ");
}

// --- the list ---------------------------------------------------------------------------------

async function listPage() {
  const tbody = document.querySelector("#b-list tbody");
  const cell = (cls = "") => `px-3 py-3 align-top ${cls}`;
  let who, data;
  try { [who, data] = await Promise.all([call("GET", "/whoami"), call("GET", "/dashboards")]); }
  catch (e) { fill(tbody, h("tr", {}, h("td", {colspan: 6, class: cell(C.err), text: e.message}))); return; }
  const list = data.dashboards;
  fill(tbody, ...(list.length ? list.map((d) => {
    const errors = (d.problems || []).filter((p) => p.level === "error").length;
    const draft = d.latest && d.latest.status === "draft" ? `v${d.latest.version}` : "—";
    return h("tr", {class: `border-b ${C.line} hover:bg-surface-alt dark:hover:bg-surface-dark-alt`},
      h("td", {class: cell()},
        h("a", {href: `/d/${encodeURIComponent(d.name)}`, class: `font-semibold ${C.ink} hover:text-cprimary-500 dark:hover:text-cprimary`, text: d.title}),
        h("div", {class: "mt-1"}, h("code", {class: C.code, text: d.name})),
        d.description ? h("p", {class: `mt-1 max-w-xl ${C.note}`, text: d.description}) : null),
      h("td", {class: cell()}, h("span", {class: pill(d.audience === "tenant" ? "ok" : ""), text: d.audience === "tenant" ? "tenants" : "internal"})),
      h("td", {class: cell(C.ink), text: d.published ? `v${d.published.version} · ${(d.published.at || "").slice(0, 16)}` : "not yet"}),
      h("td", {class: cell(C.ink), text: draft}),
      h("td", {class: cell("text-xs")}, d.audience === "internal" ? h("span", {class: C.muted, text: "internal embeds that list it"})
        : d.assignments.length ? d.assignments.map((a) => h("div", {class: C.ink, text: a.describe})) : h("span", {class: C.muted, text: "nobody yet (no rules)"})),
      h("td", {class: cell()}, h("span", {class: pill(errors ? "bad" : "ok"), text: errors ? `${errors} error${errors > 1 ? "s" : ""}` : "none"})));
  }) : [h("tr", {}, h("td", {colspan: 6, class: cell(C.muted), text: "No dashboards yet."}))]));
  if (!who.editor) {
    fill(document.getElementById("b-new"), h("p", {class: C.note,
      text: "Building dashboards is for dashboard editors (ask an admin: playgroundctl dashboard-editor <you>)."}));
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
      } catch (x) { err.textContent = x.message; }
    }},
    field("Name (in the URL and the embed)", name), field("Title", title), field("For", audience), field("Start from", from),
    h("button", {class: C.primary, type: "submit", text: "New dashboard"}), err);
  fill(document.getElementById("b-new"), form);
}

// --- one dashboard: state -----------------------------------------------------------------------

const S = {
  name: body.dataset.name, editor: false, widgets: new Map(), dims: {}, providers: [], tenants: [], embeds: [],
  dash: null, layout: null, version: 0, status: "draft", published: null, problems: [],
  device: "desktop", mode: "edit", sel: null, tab: {}, tenant: null, saving: "", saveTimer: null, scale: 1,
  undo: [], redo: [], geo: null, matched: [], left: "add", closed: new Set(["p-rest-item"]),
};
const PANEL = 232;   // a drawer's editing panel beside the frame
const TOP_H = 52;    // the top bar's height on the frame (in the page it is as tall as its filters need)

// The palette (left) and the inspector (right) fold to a rail, so the canvas can take the width. Remembered in
// this browser only (a viewer's convenience; nothing breaks without it).
const FOLD_KEY = "vetinari-builder-folded";
const folded = (() => {
  try { return {left: false, right: false, ...JSON.parse(localStorage.getItem(FOLD_KEY) || "{}")}; }
  catch (e) { return {left: false, right: false}; }
})();
function fold(side, on = !folded[side]) {
  folded[side] = on;
  try { localStorage.setItem(FOLD_KEY, JSON.stringify(folded)); } catch (e) { /* private mode: not remembered */ }
  render();
}
// Literal class names (Tailwind finds them in this file): the columns for each combination.
const COLUMNS = {
  "open/open": "grid-cols-[260px_minmax(0,1fr)_360px]", "folded/open": "grid-cols-[44px_minmax(0,1fr)_360px]",
  "open/folded": "grid-cols-[260px_minmax(0,1fr)_44px]", "folded/folded": "grid-cols-[44px_minmax(0,1fr)_44px]",
};

/** A folded column: a rail with a button to open it again (and what it holds, written down the rail). */
function rail(side, label, extra = null) {
  return h("button", {type: "button", onclick: () => fold(side, false),
    class: `flex h-full w-full flex-col items-center gap-3 rounded-radius py-2 ${C.muted} hover:bg-surface-alt hover:text-on-surface-strong
      dark:hover:bg-surface-dark dark:hover:text-on-surface-dark-strong`,
    title: `Open ${label} (${side === "left" ? "[" : "]"})`, "aria-label": `Open ${label}`},
  h("span", {class: "text-base leading-none", text: side === "left" ? "»" : "«"}),
  h("span", {class: "text-[11px] font-semibold uppercase tracking-wider [writing-mode:vertical-rl]", text: label}), extra);
}
const foldButton = (side, label) => h("button", {type: "button", class: `${C.icon} border ${C.line} shrink-0 hover:text-on-surface-strong dark:hover:text-on-surface-dark-strong`,
  title: `Fold ${label} (${side === "left" ? "[" : "]"})`, "aria-label": `Fold ${label}`, text: side === "left" ? "«" : "»",
  onclick: () => fold(side, true)});
const UNDO_LIMIT = 100;
const lay = (dev = S.device) => S.layout.layouts[dev];
const derived = (dev = S.device) => !lay(dev) || !!lay(dev).derived_from;
const meta = (name) => S.widgets.get(name);

function itemsOf(l) {   // [{spec, where}] of a device layout: canvas, the top bar, then each drawer state
  const out = (l?.canvas || []).map((spec) => ({spec, where: "canvas"}));
  for (const spec of l?.top?.items || []) out.push({spec, where: "top"});
  for (const side of ["left", "right"]) for (const st of l?.[side]?.states || [])
    for (const spec of st.items || []) out.push({spec, where: `${side}/${st.id}`});
  return out;
}
const findItem = (id) => itemsOf(lay()).find((i) => i.spec.id === id);
function newId(base) {
  const taken = new Set(itemsOf(lay()).map((i) => i.spec.id));
  const stem = (base.replace(/^demo-/, "").split("-").slice(-1)[0] || "item").replace(/[^a-z0-9_-]/g, "") || "item";
  let id = stem, n = 2;
  while (taken.has(id)) id = `${stem}${n++}`;
  return id;
}
function emitters(param) {   // items in this layout whose widget emits `param` (or anything, without one)
  return itemsOf(lay()).filter((i) => {
    const m = meta(i.spec.widget);
    return m && (m.emits || []).length && (!param || m.emits.includes(param));
  });
}
const itemTitle = (spec) => (spec.kind === "filters" ? filtersLabel(spec) : meta(spec.widget)?.title || spec.widget);
const select_ = (sel) => { S.sel = sel; renderStage(); renderInspector(); };

/** Change the layout: redraw, and save the draft a moment later (undo keeps what it was). */
function change(fn, {redraw = true, before = null} = {}) {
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

function dirty(redraw = true) {
  if (redraw) render();
  clearTimeout(S.saveTimer);
  S.saving = "unsaved";
  status();
  S.saveTimer = setTimeout(save, 900);
}

/** Undo or redo the last change (the draft saves again after). */
function undoRedo(back) {
  const from = back ? S.undo : S.redo, to = back ? S.redo : S.undo;
  if (!S.editor || !from.length) return;
  to.push(clone(S.layout));
  S.layout = from.pop();
  if (S.sel?.kind === "item" && !findItem(S.sel.id)) S.sel = null;
  dirty();
}

/** Remove an item wherever it is (the canvas or a drawer state). */
function removeItem(id) {
  change(() => {
    const L = lay();
    L.canvas = (L.canvas || []).filter((c) => c.id !== id);
    if (L.top) L.top.items = (L.top.items || []).filter((c) => c.id !== id);
    for (const side of ["left", "right"]) for (const st of L[side]?.states || []) st.items = (st.items || []).filter((c) => c.id !== id);
    if (S.sel?.id === id) S.sel = null;
  });
}

/** A copy of the selected item next to it (canvas: two columns right and two rows down; a drawer: after it). */
function duplicate(id) {
  const found = findItem(id);
  if (!found) return;
  change(() => {
    const copy = {...clone(found.spec), id: newId(found.spec.widget || "filters")};
    if (found.where === "canvas") {
      copy.x = Math.min(GRID - copy.w, copy.x + 2);
      if (typeof copy.y === "number") copy.y += 2;
      copy.z = Math.max(0, ...lay().canvas.map((c) => c.z || 0)) + 1;
      lay().canvas.push(copy);
    } else if (found.where === "top") {
      lay().top.items.splice(lay().top.items.indexOf(found.spec) + 1, 0, copy);
    } else {
      const [side, sid] = found.where.split("/");
      const st = lay()[side].states.find((x) => x.id === sid);
      st.items.splice(st.items.indexOf(found.spec) + 1, 0, copy);
    }
    S.sel = {kind: "item", id: copy.id};
  });
}

function keys(e) {
  if (e.defaultPrevented || document.querySelector("dialog[open]")) return;      // a dialog handles its own keys
  if (e.target.closest?.("input, textarea, select, [contenteditable]")) return;   // typing in a field
  const mod = e.ctrlKey || e.metaKey;
  if (!mod && S.mode !== "preview" && (e.key === "?" || (e.code === "Slash" && e.shiftKey))) { e.preventDefault(); openShortcuts(); return; }
  if (!mod && e.key === "/" && S.mode === "edit") {      // find a widget
    const f = document.querySelector(".js-pal-search");
    if (f) { e.preventDefault(); f.focus(); f.select(); return; }
  }
  if (S.mode !== "edit") return;
  if (mod && e.key.toLowerCase() === "z") { e.preventDefault(); undoRedo(!e.shiftKey); return; }
  if (mod && e.key.toLowerCase() === "y") { e.preventDefault(); undoRedo(false); return; }
  if (!mod && (e.key === "[" || e.key === "]")) { e.preventDefault(); fold(e.key === "[" ? "left" : "right"); return; }
  if (e.key === "Escape") {
    document.querySelectorAll(".js-pop").forEach((x) => { x.hidden = true; });
    if (S.sel) select_(null);
    return;
  }
  const item = S.sel?.kind === "item" ? findItem(S.sel.id) : null;
  if (!item) return;
  if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); removeItem(item.spec.id); return; }
  if (mod && e.key.toLowerCase() === "d") { e.preventDefault(); duplicate(item.spec.id); return; }
  const arrows = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
  if (item.where === "canvas" && arrows[e.key]) {
    e.preventDefault();
    const [dx, dy] = arrows[e.key].map((v) => v * (e.shiftKey ? 4 : 1));
    const sp = item.spec;
    change(() => {
      sp.x = Math.max(0, Math.min(GRID - sp.w, sp.x + dx));
      if (typeof sp.y === "number" && sp.h !== "fill") sp.y = Math.max(0, sp.y + dy);
    });
  }
}

async function save() {
  clearTimeout(S.saveTimer);
  if (S.saving !== "unsaved") return;
  S.saving = "saving";
  status();
  try {
    const r = await call("PUT", `/dashboards/${encodeURIComponent(S.name)}/draft`, {layout: S.layout, base: S.version});
    S.version = r.version;
    S.status = "draft";
    S.problems = r.problems;
    S.saving = "saved";
  } catch (e) {
    S.saving = `error: ${e.message}`;
  }
  status();
  renderProblems();
}

// --- one dashboard: the page -----------------------------------------------------------------------

async function dashboardPage() {
  try {
    const [who, d, w, dims, tenants, embeds] = await Promise.all([
      call("GET", "/whoami"), call("GET", `/dashboards/${encodeURIComponent(S.name)}`), call("GET", "/widgets"),
      call("GET", "/dimensions").catch(() => ({dimensions: {}, providers: []})),
      call("GET", "/tenants").catch(() => ({tenants: []})), call("GET", "/embeds").catch(() => [])]);
    S.editor = who.editor;
    S.dash = d;
    S.layout = clone(d.layout);
    S.layout.layouts ||= {desktop: {canvas: []}};
    S.version = d.version.version;
    S.status = d.version.status;
    S.published = d.published;
    // What is published now, to say what the draft changes (the same version: nothing to fetch).
    S.publishedLayout = !d.published ? null : d.published.version === d.version.version ? clone(d.layout)
      : (await call("GET", `/dashboards/${encodeURIComponent(S.name)}`, undefined, {version: d.published.version}).catch(() => null))?.layout || null;
    S.problems = d.problems || [];
    S.matched = d.matched || [];
    S.draftInfo = d.version.status === "draft" ? {version: d.version.version, by: d.version.by, at: d.version.at} : null;
    for (const m of w.widgets) S.widgets.set(m.name, m);
    S.dims = dims.dimensions || {};
    S.providers = dims.providers || [];
    S.tenants = (tenants.tenants || []).filter((t) => t.current);
    S.embeds = embeds;
  } catch (e) {
    fill(document.getElementById("b-toolbar"), h("span", {class: C.err, text: e.message}));
    return;
  }
  // A draft with unpublished changes was already there (someone's, or an earlier session's): ask before the first edit.
  S.askDraft = !!(S.editor && S.draftInfo && S.published && changes().length);
  window.addEventListener("resize", () => renderStage());
  document.addEventListener("keydown", keys);
  window.addEventListener("beforeunload", (e) => { if (S.saving === "unsaved" || S.saving === "saving") e.preventDefault(); });
  render();
}

function render() {
  // Preview gives the dashboard the whole width (the palette and the inspector are for editing).
  const preview = S.mode === "preview";
  const work = document.getElementById("b-work");
  work.className = `grid min-h-0 flex-1 grid-rows-[minmax(0,1fr)] ${preview ? "grid-cols-1" : COLUMNS[`${folded.left ? "folded" : "open"}/${folded.right ? "folded" : "open"}`]}`;
  for (const [id, side] of [["b-palette", "left"], ["b-inspector", "right"]]) {
    const col = document.getElementById(id);
    col.classList.toggle("p-3", !folded[side] || preview);
    col.classList.toggle("p-1", folded[side] && !preview);
  }
  document.getElementById("b-palette").hidden = preview;
  document.getElementById("b-inspector").hidden = preview;
  if (S.tenant === null) S.tenant = S.layout.audience === "tenant" ? (S.matched[0] || "") : "";
  renderToolbar(); renderPalette(); renderStage(); renderInspector();
}

function status() {
  const el = document.getElementById("b-save");
  if (!el) return;
  const s = S.saving;
  el.className = `shrink-0 text-xs ${s.startsWith("error") ? "text-danger" : C.muted}`;
  el.textContent = !S.editor ? "read-only (dashboard editors change it)" : s === "unsaved" ? "Unsaved changes…"
    : s === "saving" ? "Saving…" : s.startsWith("error") ? `Not saved: ${s.slice(7)}`
    : s === "saved" ? `Draft v${S.version} saved` : S.status === "published" ? "Up to date" : `Draft v${S.version}`;
  const ver = document.getElementById("b-ver");
  if (ver) fill(ver, ...versionPills());
}

function versionPills() {
  const errors = S.problems.filter((p) => p.level === "error").length;
  return [
    S.published ? h("span", {class: pill("ok"), text: `published v${S.published.version}`}) : h("span", {class: pill(), text: "not published"}),
    S.published && !changes().length ? h("span", {class: pill(), text: "no unpublished changes"})
      : h("button", {type: "button", class: `${pill("warn")} cursor-pointer hover:brightness-110`, onclick: () => openPublish(),
        title: "See what changed and publish", text: S.published ? `${changes().length} unpublished change${changes().length === 1 ? "" : "s"}` : `draft v${S.version}`}),
    S.editor && S.status === "draft" && S.published && changes().length
      ? h("button", {type: "button", class: `${pill()} cursor-pointer hover:brightness-110`, text: "Discard draft",
        title: "Set the draft aside and go back to what is published (History can bring it back)", onclick: () => confirmDiscard()})
      : null,
    errors ? h("span", {class: pill("bad"), text: `${errors} error${errors > 1 ? "s" : ""}`}) : null,
  ];
}

/** A small dialog: a title, what it means, and buttons ([label, onclick, kind]); Esc or a click outside cancels. */
function confirmBox(title, body, buttons) {
  const dlg = h("dialog", {class: `tw m-auto w-[min(480px,calc(100vw-32px))] rounded-lg border ${C.line} bg-surface p-0 text-sm ${C.ink} shadow-2xl backdrop:bg-black/50 dark:bg-surface-dark-alt`,
    onclose: () => dlg.remove(), onclick: (e) => { if (e.target === dlg) dlg.close(); }});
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
          try { await run(); dlg.close(); } catch (x) { err.textContent = x.message; btn.disabled = false; }
        }}))));
  document.body.append(dlg);
  dlg.showModal();
  return dlg;
}

const when = (at) => (at || "").slice(0, 16).replace("T", " ");
const changeList = () => {
  const all = changes();
  return h("ul", {class: `m-0 list-disc pl-5 ${C.muted}`}, ...all.slice(0, 8).map((c) => h("li", {text: c})),
    all.length > 8 ? h("li", {text: `and ${all.length - 8} more`}) : null);
};

/** Discard the draft: set aside (kept as 'discarded'; History brings it back), back to the published version. */
function confirmDiscard() {
  confirmBox("Discard the draft?", [
    h("p", {text: `Draft v${S.version} changes ${changes().length} thing${changes().length === 1 ? "" : "s"} from published v${S.published.version}:`}),
    changeList(),
    h("p", {class: C.note, text: "It is set aside, not deleted: History can bring it back."})],
  [["Keep editing", null], ["Discard draft", async () => {
    await save();
    await call("POST", `/dashboards/${encodeURIComponent(S.name)}/discard`, {base: S.version});
    location.reload();
  }, "danger"]]);
}

/** The first edit of a draft that was already open: continue it, or start again from what is published. */
function askDraft(goOn) {
  const d = S.draftInfo;
  confirmBox("This dashboard has an unpublished draft", [
    h("p", {text: `Draft v${d.version}${d.by ? ` by ${d.by}` : ""}${d.at ? `, saved ${when(d.at)}` : ""}, changes ${changes().length} thing${changes().length === 1 ? "" : "s"} from published v${S.published.version}:`}),
    changeList(),
    h("p", {class: C.note, text: "Continue it, or start again from what is published (the draft is set aside: History can bring it back)."})],
  [["Start from published", async () => {
    await call("POST", `/dashboards/${encodeURIComponent(S.name)}/discard`, {base: S.version});
    location.reload();
  }], ["Continue the draft", async () => { goOn(); }, "primary"]]);
}

const seg = (items, current, onPick) => h("span", {class: C.seg}, ...items.map(([v, text]) =>
  h("button", {type: "button", class: C.segBtn, "aria-pressed": String(v === current), text, onclick: () => onPick(v)})));

function renderToolbar() {
  const tenantSel = select({"aria-label": "Preview as", class: `${C.field} max-w-64 shrink-0`, onchange: (e) => { S.tenant = e.target.value; renderStage(); }},
    option("", "Preview as staff (no tenant)"),
    ...S.tenants.map((t) => option(t.tenant, `Preview as ${t.name}`, t.tenant === S.tenant)));
  fill(document.getElementById("b-toolbar"),
    h("a", {href: "/dashboards", class: "shrink-0 text-sm text-cprimary-500 hover:underline dark:text-cprimary", text: "← Dashboards"}),
    h("h1", {class: `m-0 shrink-0 truncate text-lg font-bold ${C.ink}`, text: S.layout.title || S.name}),
    h("code", {class: `${C.code} shrink-0 whitespace-nowrap`, text: S.name}),
    h("span", {class: pill(S.layout.audience === "tenant" ? "ok" : ""), text: S.layout.audience === "tenant" ? "for tenants" : "internal"}),
    h("span", {id: "b-ver", class: "flex shrink-0 gap-1.5"}, ...versionPills()),
    h("span", {class: "flex-1"}),
    seg(DEVICES.map((d) => [d, d[0].toUpperCase() + d.slice(1)]), S.device, (d) => { S.device = d; S.sel = null; S.scrollTop = 0; render(); }),
    seg([["edit", "Edit"], ["preview", "Preview"]], S.mode, async (m) => { await save(); S.mode = m; S.viewing = null; render(); }),
    S.mode === "preview" && S.layout.audience === "tenant" ? tenantSel : null,
    h("span", {id: "b-save"}),
    // History (a panel in the settings column) and the editing shortcuts belong to Edit: Preview has neither
    S.mode === "preview" ? null : h("button", {type: "button", class: C.ghost, text: "History", onclick: () => select_({kind: "history"})}),
    S.mode === "preview" ? null : h("button", {type: "button", class: `${C.ghost} px-2.5 font-mono`, text: "?", title: "Keyboard shortcuts (?)",
      "aria-label": "Keyboard shortcuts", "aria-haspopup": "dialog", onclick: () => openShortcuts()}),
    S.editor ? h("button", {type: "button", class: `${C.primary} shrink-0`, text: "Publish…", "aria-haspopup": "dialog", onclick: () => openPublish()}) : null);
  status();
}

// --- publishing: what changed, the problems, then publish (a modal) ----------------------------------

/** What the draft changes against the published version, in words (empty: nothing). */
function changes(a = S.publishedLayout, b = S.layout) {
  if (!a) return b ? ["The first version"] : [];
  if (JSON.stringify(a) === JSON.stringify(b)) return [];
  const out = [];
  const same = (x, y) => JSON.stringify(x ?? null) === JSON.stringify(y ?? null);
  for (const [k, label] of [["title", "Title"], ["description", "Description"], ["audience", "Who it's for"]])
    if (!same(a[k], b[k])) out.push(`${label} changed`);
  const fa = new Map((a.filters || []).map((f) => [f.id, f])), fb = new Map((b.filters || []).map((f) => [f.id, f]));
  for (const [id, f] of fb) if (!fa.has(id)) out.push(`Filter "${f.label || id}" added`); else if (!same(fa.get(id), f)) out.push(`Filter "${f.label || id}" changed`);
  for (const [id, f] of fa) if (!fb.has(id)) out.push(`Filter "${f.label || id}" removed`);
  const where = (w) => (w === "canvas" ? "the canvas" : w === "top" ? "the top bar" : `the ${w.split("/")[0]} drawer (${w.split("/")[1]})`);
  const box = (sp) => [sp.x, sp.y, sp.w, sp.h, sp.z];
  const rest = (sp) => ({...sp, x: 0, y: 0, w: 0, h: 0, z: 0});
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
    const shell = (l, side) => l[side] && (side === "top" ? {} : {...l[side], states: (l[side].states || []).map((st) => ({...st, items: null}))});
    for (const side of ["top", "left", "right"]) {
      const sa = shell(la, side), sb = shell(lb, side);
      const label = side === "top" ? "Top bar" : `${side[0].toUpperCase() + side.slice(1)} drawer`;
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
async function openPublish() {
  if (!S.editor) return;
  await save();
  const all = changes(), errors = S.problems.filter((p) => p.level === "error"), warnings = S.problems.filter((p) => p.level !== "error");
  const nothing = !!S.published && !all.length;
  const note = input({placeholder: "What changed (optional: History shows it)", "aria-label": "Note"});
  const err = h("p", {class: `${C.err} empty:hidden`});
  const dlg = h("dialog", {class: `tw m-auto w-[min(560px,calc(100vw-32px))] rounded-lg border ${C.line} bg-surface p-0 text-sm ${C.ink} shadow-2xl backdrop:bg-black/50 dark:bg-surface-dark-alt`,
    onclose: () => dlg.remove()});
  const problem = (p) => {
    const at = problemPlace(p.where);
    const go = at.id ? () => {
      dlg.close();
      S.mode = "edit";
      if (at.dev && DEVICES.includes(at.dev)) S.device = at.dev;
      render();
      if (findItem(at.id)) select_({kind: "item", id: at.id});
    } : null;
    return h(go ? "button" : "div", {type: go ? "button" : null, onclick: go, title: go ? "Show it in the builder" : null,
      class: `w-full rounded-radius border-l-[3px] px-2.5 py-1.5 text-left text-xs ${C.ink} ${p.level === "error" ? "border-danger bg-danger/10" : "border-cdeepOrange bg-cdeepOrange/10"} ${go ? "cursor-pointer hover:brightness-110" : ""}`},
    h("span", {class: `mb-0.5 block text-[11px] font-semibold ${C.muted}`, text: at.label}), p.message);
  };
  const block = (title, ...kids) => h("div", {class: "grid gap-1.5"},
    h("div", {class: `text-[11px] font-semibold uppercase tracking-wider ${C.muted}`, text: title}), ...kids);
  const publish = h("button", {type: "button", class: C.primary, text: `Publish v${S.version}`,
    disabled: errors.length || nothing ? true : null, onclick: async () => {
      err.textContent = "";
      publish.disabled = true;
      try {
        const r = await call("POST", `/dashboards/${encodeURIComponent(S.name)}/publish`, {version: S.version, note: note.value});
        S.published = {version: r.version, note: note.value};
        S.publishedLayout = clone(S.layout);
        S.status = "published";
        S.problems = r.problems;
        dlg.close();
        status();
        renderInspector();
      } catch (x) {
        if (x.problems) { S.problems = x.problems; renderInspector(); }
        err.textContent = x.message;
        publish.disabled = false;
      }
    }});
  fill(dlg,
    h("div", {class: `flex items-center justify-between gap-3 border-b ${C.line} px-5 py-3`},
      h("h2", {class: C.h2, text: `Publish ${S.layout.title || S.name}`}),
      h("button", {type: "button", class: C.icon, text: "✕", "aria-label": "Close", onclick: () => dlg.close()})),
    h("div", {class: "grid max-h-[65vh] gap-5 overflow-y-auto px-5 py-4"},
      h("p", {class: C.note, text: S.published
        ? `Now published: v${S.published.version}. Embeds show the new version within a minute; it's checked against the widgets on main first.`
        : "Its first version: embeds that list it show it within a minute (to tenants once a rule matches them)."}),
      !S.published ? null : block(nothing ? "Changes" : `Changes since v${S.published.version} · ${all.length}`,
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

// --- the palette and layers --------------------------------------------------------------------------

const heading = (text) => h("div", {class: C.section, text});

/** A collapsible section of the inspector; S.closed remembers which are folded. */
function section(key, title, ...kids) {
  const d = h("details", {class: `group/s border-t ${C.line} pt-3 first:border-t-0 first:pt-0`, open: !S.closed.has(key) ? true : null},
    h("summary", {class: `flex cursor-pointer list-none items-center justify-between py-1 text-[11px] font-semibold uppercase tracking-wider ${C.muted}
      hover:text-on-surface-strong dark:hover:text-on-surface-dark-strong [&::-webkit-details-marker]:hidden`},
      h("span", {text: title}), h("span", {class: "transition-transform group-open/s:rotate-90", text: "›"})),
    h("div", {class: "mt-2 grid grid-cols-[minmax(0,1fr)] gap-3"}, ...kids));
  d.addEventListener("toggle", () => { if (d.open) S.closed.delete(key); else S.closed.add(key); });
  return d;
}

function renderPalette() {
  const box = document.getElementById("b-palette");
  if (folded.left && S.mode === "edit") { fill(box, rail("left", "Add and layers")); return; }
  if (S.mode !== "edit" || derived()) {
    fill(box, h("p", {class: C.note, text: S.mode !== "edit" ? "Previewing: switch to Edit to change it."
      : "This device follows the desktop layout: lay it out by hand to change it."}));
    return;
  }
  const count = itemsOf(lay()).length;
  const tabs = h("div", {class: "mb-3 flex items-center gap-2"}, h("div", {class: `${C.seg} flex flex-1`},
    ...[["add", "Add"], ["layers", `Layers · ${count}`]].map(([v, text]) => h("button", {type: "button",
      class: `${C.segBtn} flex-1`, "aria-pressed": String(S.left === v), text, onclick: () => { S.left = v; renderPalette(); }}))),
  foldButton("left", "the palette"));
  if (S.left === "layers") { fill(box, tabs, layers()); return; }
  // Finding a widget among hundreds: words (all must match: name, title, category, tags, kind, description),
  // chips (connects here, not used yet, a kind, internal ones on a tenant dashboard), categories that fold.
  const P = (S.pal ||= {q: "", connects: false, unused: false, kind: "", internal: false, open: new Set()});
  const q = input({type: "search", placeholder: "Search widgets…  ( / )", "aria-label": "Search widgets", value: P.q,
    class: `${C.input} js-pal-search`});
  const chipsBox = h("div", {class: "mt-2 flex flex-wrap gap-1.5"});
  const countLine = h("p", {class: `mt-1.5 ${C.note}`});
  const list = h("div", {class: "mt-2 grid grid-cols-[minmax(0,1fr)] gap-1.5"});
  const all = [...S.widgets.values()];
  const tenantDash = S.layout.audience === "tenant";
  // What this dashboard can feed a widget: parameters its filters set, and what its widgets emit.
  const used = new Set(itemsOf(lay()).map((i) => i.spec.widget).filter(Boolean));
  const fed = new Set();
  for (const {spec} of itemsOf(lay())) {
    for (const [name, b] of Object.entries(spec.params || {})) if (b && b.filter) fed.add(name);
    for (const e of (spec.widget && meta(spec.widget)?.emits) || []) fed.add(e);
  }
  const connects = (m) => (m.params || []).some((p) => fed.has(p.name));
  const kinds = [...new Set(all.map((m) => m.kind).filter(Boolean))].sort();
  const chip = (label, on, toggle, title) => h("button", {type: "button", title, "aria-pressed": String(on),
    class: `rounded-full border ${C.line} px-2.5 py-0.5 text-[11px] font-medium ${C.muted} transition-colors hover:bg-black/5
      dark:hover:bg-white/10 aria-pressed:border-cprimary aria-pressed:bg-cprimary/15 aria-pressed:text-cprimary-600
      dark:aria-pressed:text-cprimary`, text: label, onclick: () => { toggle(); draw(); }});
  const draw = () => {
    const words = P.q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const hay = (m) => [m.name, m.title, m.category, m.kind, ...(m.tags || []), m.description].join(" ").toLowerCase();
    const shown = all.filter((m) => (!words.length || words.every((w) => hay(m).includes(w)))
      && (!P.connects || connects(m)) && (!P.unused || !used.has(m.name)) && (!P.kind || m.kind === P.kind)
      && (!tenantDash || P.internal || m.tenant));
    const titleHit = (m) => words.length && words.every((w) => m.title.toLowerCase().includes(w));
    fill(chipsBox,
      fed.size ? chip("Connects here", P.connects, () => { P.connects = !P.connects; },
        "Widgets taking a parameter this dashboard's filters set or its widgets emit") : null,
      chip("Not used yet", P.unused, () => { P.unused = !P.unused; }, "Leave out the widgets already on this dashboard"),
      ...kinds.map((k) => chip(k, P.kind === k, () => { P.kind = P.kind === k ? "" : k; }, `Only ${k} widgets`)),
      tenantDash ? chip("Show internal", P.internal, () => { P.internal = !P.internal; },
        "Internal widgets can't go on a tenant dashboard; show them anyway") : null);
    countLine.textContent = shown.length === all.length ? `${all.length} widget${all.length === 1 ? "" : "s"}`
      : `Showing ${shown.length} of ${all.length}`;
    const groups = new Map();
    for (const m of shown) {
      const c = m.category || "Other";
      if (!groups.has(c)) groups.set(c, []);
      groups.get(c).push(m);
    }
    // Folding by default only helps when there is a lot to scroll past: several categories, many widgets.
    const filtering = words.length || P.connects || P.unused || P.kind || groups.size < 2 || shown.length <= 40;
    const out = [];
    if (!words.length || "filters dropdowns layout".includes(words.join(" ")))
      out.push(heading("Layout"), palItem({kind: "filters"}, "Filters", "dropdowns: canvas, drawer or top bar"));
    for (const [cat, ms] of [...groups.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
      // A big category starts folded until a search or a chip narrows the list; a click opens or folds it.
      const open = filtering || ms.length <= 12 ? !P.open.has(`-${cat}`) : P.open.has(cat);
      out.push(h("button", {type: "button", class: `${C.section} flex w-full items-center justify-between text-left hover:text-on-surface-strong
        dark:hover:text-on-surface-dark-strong`, "aria-expanded": String(open), onclick: () => {
        const key = filtering || ms.length <= 12 ? `-${cat}` : cat;
        if (P.open.has(key)) P.open.delete(key); else P.open.add(key);
        draw();
      }}, h("span", {text: `${cat} · ${ms.length}`}), h("span", {class: open ? "rotate-90 transition-transform" : "transition-transform", text: "›"})));
      if (!open) continue;
      ms.sort((a, b) => (titleHit(b) - titleHit(a)) || a.title.localeCompare(b.title));
      for (const m of ms) {
        const off = tenantDash && !m.tenant;
        const sub = off ? "internal only: not on a tenant dashboard"
          : [m.name, m.kind, used.has(m.name) ? "on it" : null, connects(m) ? "connects" : null].filter(Boolean).join(" · ");
        out.push(palItem({widget: m.name}, m.title, sub, off));
      }
    }
    if (!shown.length) out.push(h("p", {class: C.note, text: "No widget matches: try fewer words, or turn a chip off."}));
    fill(list, ...out);
  };
  q.oninput = () => { P.q = q.value; draw(); };
  draw();
  fill(box, tabs, q, chipsBox, countLine,
    S.editor ? h("p", {class: `mt-1 ${C.note}`, text: "Drag onto the canvas or into a drawer, or press +."}) : null, list);
}

/** Every item of this layout, front to back, then each drawer's states: select one even when it's covered. */
function layers() {
  const L = lay();
  const row = (spec, depth = 0) => h("div", {
    class: `group flex cursor-pointer items-center gap-2 rounded-radius py-1 pr-1 text-[13px] ${C.ink} hover:bg-surface-alt dark:hover:bg-surface-dark
      data-[sel]:bg-cprimary/15`,
    style: `padding-left:${8 + depth * 12}px`, role: "button", tabindex: "0", title: spec.id,
    "data-sel": S.sel?.id === spec.id ? "" : null, onclick: () => select_({kind: "item", id: spec.id})},
  h("span", {class: "min-w-0 flex-1 truncate", text: itemTitle(spec)}),
  h("code", {class: `max-w-16 shrink-0 truncate font-mono text-[10px] ${C.muted}`, text: spec.id}),
  S.editor ? h("button", {type: "button", class: `${C.icon} invisible group-hover:visible group-data-[sel]:visible`,
    title: `Remove ${spec.id}`, "aria-label": `Remove ${spec.id}`, text: "✕",
    onclick: (e) => { e.stopPropagation(); removeItem(spec.id); }}) : null);
  const group = (text, sel, onclick) => h(onclick ? "button" : "div", {type: onclick ? "button" : null, onclick,
    "data-sel": sel ? "" : null,
    class: `mt-1.5 w-full rounded-radius px-2 py-1 text-left text-[11px] font-semibold ${C.muted} ${onclick ? "hover:bg-surface-alt dark:hover:bg-surface-dark" : ""} data-[sel]:bg-cprimary/15`, text});
  // Front first: a higher layer, or on the same layer the later one (it's drawn over the earlier).
  const canvas = (L.canvas || []).map((c, i) => [c, i]).sort((a, b) => (b[0].z || 0) - (a[0].z || 0) || b[1] - a[1]).map(([c]) => c);
  const out = [group("Canvas · front first"), ...canvas.map((c) => row(c))];
  if (!canvas.length) out.push(h("p", {class: `px-2 ${C.note}`, text: "Nothing yet"}));
  if (L.top) {
    out.push(group("Top bar", S.sel?.kind === "top", () => select_({kind: "top"})));
    for (const it of L.top.items || []) out.push(row(it, 1));
  }
  for (const side of ["left", "right"]) {
    if (!L[side]) continue;
    out.push(group(`${side === "left" ? "Left" : "Right"} drawer`, S.sel?.kind === "drawer" && S.sel.side === side,
      () => select_({kind: "drawer", side})));
    for (const st of L[side].states) {
      out.push(h("div", {class: `px-3 pt-1 text-[11px] italic ${C.muted}`, text: stateLabel(st)}));
      for (const it of st.items || []) out.push(row(it, 1));
    }
  }
  return h("div", {class: "js-layers grid grid-cols-[minmax(0,1fr)] gap-px"}, ...out);
}

function palItem(spec, title, sub, off = false) {
  const item = h("div", {
    class: `relative select-none touch-none rounded-radius border ${C.line} bg-surface-alt py-2 pl-3 pr-10 dark:bg-surface-dark
      ${off ? "cursor-not-allowed opacity-50" : "cursor-grab hover:border-cprimary"}`,
    "aria-disabled": off ? "true" : null, title: off ? sub : `Drag ${title} onto the canvas or into a drawer`},
  h("span", {class: `block truncate text-[13px] font-semibold ${C.ink}`, text: title}),
  h("small", {class: `block truncate text-[11px] ${C.muted}`, text: sub}),
  !off && S.editor ? h("button", {type: "button", class: `js-add absolute right-1.5 top-1/2 -translate-y-1/2 ${C.btn} size-7 p-0 text-base`,
    title: `Add ${title} to the canvas`, "aria-label": `Add ${title} to the canvas`, text: "+",
    onclick: (e) => { e.stopPropagation(); addToCanvas(spec, 0, nextFreeRow()); }}) : null);
  if (!off && S.editor) item.addEventListener("pointerdown", (e) => { if (!e.target.closest(".js-add")) dragNew(e, spec, title); });
  return item;
}

/** Drag a new item from the palette: a ghost follows the pointer; it lands on the canvas (where it's dropped)
 *  or in the drawer state under the pointer. A press without moving adds nothing. */
function dragNew(e, spec, title) {
  if (e.button !== 0) return;
  e.preventDefault();
  const start = [e.clientX, e.clientY];
  let ghost = null, target = null;
  const find = (x, y) => {
    const under = document.elementFromPoint(x, y);
    const t = under?.closest(".js-items") || under?.closest(".js-canvas") || null;
    return t?.dataset.side === "top" && spec.kind !== "filters" ? null : t;     // the top bar holds filters only
  };
  const move = (ev) => {
    if (!ghost) {
      if (Math.hypot(ev.clientX - start[0], ev.clientY - start[1]) < 6) return;
      ghost = h("div", {class: "pointer-events-none fixed left-0 top-0 z-[5000] rounded-radius bg-cprimary px-2.5 py-1.5 text-xs font-semibold text-on-cprimary shadow-xl", text: title});
      document.body.append(ghost);
      document.body.classList.add("dragging");
    }
    ghost.style.transform = `translate(${ev.clientX + 12}px, ${ev.clientY + 12}px)`;
    const t = find(ev.clientX, ev.clientY);
    if (t !== target) { target?.classList.remove("drop-target"); t?.classList.add("drop-target"); target = t; }
  };
  const up = (ev) => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    window.removeEventListener("pointercancel", up);
    document.body.classList.remove("dragging");
    ghost?.remove();
    target?.classList.remove("drop-target");
    if (!ghost || !target || ev.type === "pointercancel") return;
    if (target.matches(".js-canvas")) {
      const r = target.getBoundingClientRect();
      addToCanvas(spec, Math.round((ev.clientX - r.left) / S.geo.col), Math.round((ev.clientY - r.top) / S.geo.row));
    } else if (target.dataset.side === "top") addToTop(spec);
    else addToState(target.dataset.side, target.dataset.state, spec);
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
  window.addEventListener("pointercancel", up);
}

function nextFreeRow() {
  return Math.max(0, ...(lay().canvas || []).filter((c) => typeof c.h === "number").map((c) => c.y + c.h));
}

function defaults(spec) {
  const m = spec.widget && meta(spec.widget);
  const map = m && ((m.tags || []).includes("map") || m.kind === "picker" && /map/.test(m.name));
  if (spec.kind === "filters") return {w: 8, h: "auto", attrs: {}};
  // A map on an empty canvas is its background (full screen, no frame); among other cards, one more framed card.
  const cards = (lay().canvas || []).filter((c) => c.kind !== "filters");
  if (map && !cards.length) return {w: GRID, h: "fill", attrs: {fill: true, frameless: true, header: "none", "map-controls": "bottom-left"}};
  if (map) return {w: 24, h: 60, attrs: {}};
  return {w: 16, h: 40, attrs: {}};
}

function addToCanvas(spec, x, y) {
  change(() => {
    const d = defaults(spec);
    const canvas = (lay().canvas ||= []);
    const id = newId(spec.widget || "filters");
    const z = Math.max(-1, ...canvas.map((c) => c.z || 0)) + 1;
    const w = Math.min(d.w, GRID);
    canvas.push({id, ...spec, x: Math.max(0, Math.min(x, GRID - w)), y: d.h === "fill" ? 0 : y, w: d.h === "fill" ? GRID : w,
      h: d.h, z: d.h === "fill" ? 0 : z, attrs: d.attrs, params: {}});
    S.sel = {kind: "item", id};
  });
}

function addToTop(spec) {
  change(() => {
    const id = newId("filters");
    (lay().top ||= {items: []}).items.push({id, ...spec});
    S.sel = {kind: "item", id};
  });
}

function addToState(side, stateId, spec) {
  change(() => {
    const st = lay()[side].states.find((s) => s.id === stateId);
    const id = newId(spec.widget || "filters");
    (st.items ||= []).push({id, ...spec, attrs: spec.widget ? {frameless: true} : {}, params: {}});
    S.sel = {kind: "item", id};
  });
}

// --- the stage: canvas and drawers (edit), or the dashboard itself (preview) --------------------------

function renderStage() {
  const stage = document.getElementById("b-stage");
  const [fw, fh] = FRAME[S.device];
  if (S.mode === "preview") return renderPreview(stage, fw, fh);
  const bar = h("div", {class: "mb-3 flex flex-wrap items-center gap-2"});
  const parts = [bar];
  if (derived()) {
    parts.push(h("div", {class: `mb-3 flex flex-wrap items-center gap-3 rounded-lg border border-dashed ${C.line} px-4 py-3 ${C.note}`},
      h("span", {}, h("b", {class: C.ink, text: `${S.device[0].toUpperCase() + S.device.slice(1)} follows the desktop layout. `}),
        "The canvas stacks (full-height items take what's left) and drawers become bottom sheets, as shown below."),
      S.editor ? h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "Lay it out by hand", onclick: () => change(() => {
        S.layout.layouts[S.device] = clone(lay("desktop"));
      })}) : null));
    // What it looks like now: the dashboard itself at this device's size.
    const live = h("div", {class: "js-derived"});
    parts.push(live);
    fill(stage, ...parts);
    renderPreview(live, fw, fh, {note: false});
    return;
  }
  if (S.device !== "desktop" && S.editor)
    bar.append(h("button", {type: "button", class: `${C.ghost} ${C.small}`, text: "Follow the desktop layout again",
      onclick: () => change(() => { S.layout.layouts[S.device] = {derived_from: "desktop"}; S.sel = null; })}));
  if (S.editor && !lay().top)
    bar.append(h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "+ Top bar", title: "A bar fixed across the top, for filters",
      onclick: () => change(() => {
        const L = lay();
        // the filters the canvas or drawers don't already show go in it
        L.top = {items: (S.layout.filters || []).length && !itemsOf(L).some((i) => i.spec.kind === "filters") ? [{id: newId("filters"), kind: "filters"}] : []};
        S.sel = {kind: "top"};
      })}));
  for (const side of ["left", "right"]) if (S.editor && !lay()[side])
    bar.append(h("button", {type: "button", class: `${C.btn} ${C.small}`, text: `+ ${side === "left" ? "Left" : "Right"} drawer`, onclick: () => change(() => {
      lay()[side] = {width: 380, mode: "overlay", open: true, states: [{id: "default", title: "", when: null, items: []}]};
      S.sel = {kind: "drawer", side};
    })}));
  // A canvas may run below the screen (the page scrolls it): the frame is the screen, and the canvas scrolls in it.
  const topRows = lay().top ? TOP_H : 0;
  const usedRows = Math.max(0, ...(lay().canvas || []).filter((c) => typeof c.h === "number").map((c) => (c.y || 0) + c.h));
  const tall = usedRows * ROW > fh - topRows;
  const canvasH = Math.max(fh - topRows, (usedRows + (S.editor ? 16 : 0)) * ROW);   // room below, to drag into
  bar.append(h("span", {class: `ml-auto ${C.note}`, text: `${GRID} columns · rows of ${ROW}px · ${fw}×${fh}`
    + (tall ? ` · the canvas runs to ${usedRows * ROW + topRows}px and scrolls` : "")}));

  // The drawers are edited in panels beside the frame (so they never cover the canvas); on the frame, a dashed
  // outline shows where each will sit. A drawer "beside the canvas" narrows the canvas, as it does in the page.
  const sides = ["left", "right"].filter((sd) => lay()[sd]);
  // Drawer panels beside the frame, or in a row below it: whichever leaves the canvas bigger.
  const W = Math.max(280, stage.clientWidth - 34), H = Math.max(240, stage.clientHeight - 72), BELOW = 230;
  const topH = lay().top ? TOP_H : 0;
  const beside = Math.min(1, (W - sides.length * (PANEL + 12)) / fw, H / fh);
  const under = sides.length ? Math.min(1, W / fw, (H - BELOW - 12) / fh) : 0;
  const below = under > beside;
  const scale = (S.scale = Math.max(0.2, below ? under : beside));
  const push = (sd) => (lay()[sd]?.mode === "push" && lay()[sd].open !== false ? Math.min(lay()[sd].width || 380, fw * 0.6) : 0);
  const inset = {left: push("left") * scale, right: push("right") * scale};
  const cw = fw * scale - inset.left - inset.right;
  const col = cw / GRID;
  S.geo = {col, row: ROW * scale};
  const frame = h("div", {class: `relative shrink-0 overflow-hidden rounded-md border ${C.line} bg-surface shadow-sm dark:bg-surface-dark-alt`,
    style: `width:${fw * scale}px;height:${fh * scale}px`});
  const scroller = h("div", {class: "js-scroller absolute inset-x-0 bottom-0 overflow-y-auto overflow-x-hidden [scrollbar-width:thin]",
    style: `top:${topH * scale}px`, onscroll: () => { S.scrollTop = scroller.scrollTop; }});
  const canvas = h("div", {class: "js-canvas canvas-grid absolute top-0",
    style: `height:${canvasH * scale}px;left:${inset.left}px;right:${inset.right}px;--col:${col}px;--row8:${ROW * 4 * scale}px`});
  scroller.append(canvas);
  frame.append(scroller);
  // Where the first screen ends: what a viewer sees before scrolling.
  if (canvasH > fh - topH) canvas.append(h("div", {class: "pointer-events-none absolute inset-x-0 border-t-2 border-dashed border-cdeepOrange/70",
    style: `top:${(fh - topH) * scale}px;z-index:800`},
  h("span", {class: "absolute right-1 -top-5 rounded bg-cdeepOrange/90 px-1.5 py-0.5 text-[10px] font-semibold text-white",
    text: "bottom of the screen · the page scrolls below"})));
  if (topH) frame.append(topBar(scale));
  canvas.addEventListener("pointerdown", (e) => { if (e.target === canvas) select_(null); });
  for (const spec of lay().canvas || []) canvas.append(box(spec, col, scale, fh - topH));
  for (const sd of sides) frame.append(drawerOutline(sd, scale, inset[sd], topH * scale));
  if (below) parts.push(h("div", {class: "grid justify-center gap-3"}, frame,
    h("div", {class: "flex justify-between gap-3", style: `width:${fw * scale}px`},
      lay().left ? drawerEdit("left", BELOW, true) : h("span"), lay().right ? drawerEdit("right", BELOW, true) : null)));
  else parts.push(h("div", {class: "flex items-start justify-center gap-3"},
    lay().left ? drawerEdit("left", fh * scale) : null, frame, lay().right ? drawerEdit("right", fh * scale) : null));
  fill(stage, ...parts);
  scroller.scrollTop = S.scrollTop || 0;      // a redraw (an edit) keeps the place
}

/** Where a drawer sits on the frame: a dashed outline (clicks go through to the canvas below it). */
/** The top bar on the frame: its filters items (select one; drop Filters here), and its settings. */
function topBar(scale) {
  const T = lay().top;
  const selected = S.sel?.kind === "top";
  return h("div", {
    class: `js-items absolute inset-x-0 top-0 flex items-center gap-1.5 overflow-hidden border-b border-dashed px-2
      ${selected ? "border-cprimary bg-cprimary/15" : "border-csecondary-700 bg-[color-mix(in_srgb,var(--color-csecondary)_10%,var(--color-surface))] dark:bg-[color-mix(in_srgb,var(--color-csecondary)_14%,var(--color-surface-dark-alt))]"}`,
    style: `height:${TOP_H * scale}px;z-index:950`, "data-side": "top",
    onclick: (e) => { if (e.target === e.currentTarget) select_({kind: "top"}); }},
  h("button", {type: "button", class: `shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${C.muted} hover:bg-surface-alt dark:hover:bg-surface-dark`,
    text: "Top bar", title: "Top bar settings", onclick: () => select_({kind: "top"})}),
  ...(T.items || []).map((spec) => h("button", {type: "button",
    class: `min-w-0 truncate rounded border border-dashed border-csecondary-700 bg-surface/80 px-2 py-0.5 text-[11px] ${C.ink} dark:bg-surface-dark-alt/80
      data-[sel]:ring-2 data-[sel]:ring-cprimary`,
    "data-sel": S.sel?.id === spec.id ? "" : null, text: filtersLabel(spec), onclick: () => select_({kind: "item", id: spec.id})})),
  !(T.items || []).length ? h("span", {class: `truncate text-[11px] ${C.muted}`, text: "Drop Filters here"}) : null);
}

/** What a filters item shows, in words: "Filters: Region, Type". */
function filtersLabel(spec) {
  const all = S.layout.filters || [];
  const shown = Array.isArray(spec.filters) ? all.filter((f) => spec.filters.includes(f.id)) : all;
  return `Filters: ${shown.map((f) => f.label || f.id).join(", ") || "none yet"}`;
}

function drawerOutline(side, scale, inset, top = 0) {
  const dr = lay()[side];
  const w = inset || Math.min((dr.width || 380) * scale, FRAME[S.device][0] * scale * 0.6);
  const selected = S.sel?.kind === "drawer" && S.sel.side === side;
  return h("div", {
    class: `pointer-events-none absolute border-2 border-dashed ${selected ? "border-cprimary" : "border-cprimary/40"} bg-cprimary/5
      inset-y-0 ${side === "left" ? "left-0" : "right-0"}`,
    style: `width:${w}px;z-index:900;${top ? `margin-top:${top}px` : ""}`},
  h("span", {class: `absolute left-1 top-1 rounded bg-surface/90 px-1.5 py-0.5 text-[10px] font-semibold ${C.muted} dark:bg-surface-dark-alt/90`,
    text: `${side === "left" ? "Left" : "Right"} drawer · ${inset ? "beside" : "over"} the canvas`}));
}

/** A framed widget in a cell of a set height sits inset from its cell in the page (the gutter between cards, CARD_GAP
 *  in embed.js): drawn the same here, so cards placed edge to edge don't look as if they touch. */
const CARD_GAP = 5;
const carded = (spec) => !!spec.widget && typeof spec.h === "number" && !(spec.attrs || {}).frameless;

function boxGeometry(el, spec, col, scale, fh) {
  const g = carded(spec) ? CARD_GAP * scale : 0;
  el.style.left = `${spec.x * col + g}px`;
  el.style.width = `${spec.w * col - 2 * g}px`;
  el.style.top = `${spec.y * ROW * scale + g}px`;
  // auto: drawn AUTO_ROWS tall (embed.js measures the page's layout from this height and moves what's below)
  el.style.height = spec.h === "fill" ? `${fh * scale - spec.y * ROW * scale}px` : spec.h === "auto" ? `${12 * ROW * scale}px`
    : `${spec.h * ROW * scale - 2 * g}px`;
  el.style.zIndex = String(spec.z || 0);
}

function box(spec, col, scale, fh) {
  const m = spec.widget && meta(spec.widget);
  const gone = spec.widget && (!m || (S.layout.audience === "tenant" && !m.tenant));
  // Opaque tints (mixed with the surface): boxes stacked on each other don't add up to a bright fill.
  const tone = gone ? "border-danger bg-[color-mix(in_srgb,var(--color-danger)_12%,var(--color-surface))] dark:bg-[color-mix(in_srgb,var(--color-danger)_18%,var(--color-surface-dark-alt))]"
    : spec.kind === "filters" ? "border-dashed border-csecondary-700 bg-[color-mix(in_srgb,var(--color-csecondary)_14%,var(--color-surface))] dark:bg-[color-mix(in_srgb,var(--color-csecondary)_16%,var(--color-surface-dark-alt))]"
    : "border-cprimary bg-[color-mix(in_srgb,var(--color-cprimary)_12%,var(--color-surface))] dark:bg-[color-mix(in_srgb,var(--color-cprimary)_16%,var(--color-surface-dark-alt))]";
  // A full-height box (a map) labels itself at the bottom: panels placed over it sit at the top.
  const el = h("div", {
    class: `js-box absolute flex cursor-move touch-none select-none flex-col overflow-hidden rounded border px-2 py-1.5 text-xs ${tone} ${C.ink}
      ${spec.h === "fill" ? "justify-end" : "justify-start"}
      ${spec.h === "auto" ? "border-dashed" : ""} data-[sel]:ring-2 data-[sel]:ring-cprimary data-[sel]:ring-offset-1
      data-[dragging]:opacity-85 data-[dragging]:shadow-xl data-[dragging]:cursor-grabbing`,
    "data-sel": S.sel?.id === spec.id ? "" : null},
  h("div", {class: "flex min-w-0 items-center gap-1.5"}, h("b", {class: "truncate", text: itemTitle(spec)}), (() => {   // items exactly under this one (same place, drawn before it): otherwise invisible
    const all = lay().canvas || [];
    const under = all.filter((o) => o !== spec && o.x === spec.x && o.y === spec.y && o.w === spec.w && o.h === spec.h
      && ((o.z || 0) < (spec.z || 0) || ((o.z || 0) === (spec.z || 0) && all.indexOf(o) < all.indexOf(spec)))).length;
    return under ? h("span", {class: "shrink-0 rounded bg-cdeepOrange/20 px-1.5 py-0.5 text-[10px] font-semibold text-cdeepOrange",
      text: `+${under} under it`, title: "Items in exactly the same place: see Layers"}) : null;
  })()),
  h("code", {class: `block truncate font-mono text-[11px] ${C.muted}`, text: `${spec.id}${spec.h === "fill" ? " · fills" : spec.h === "auto" ? " · grows to its content; what's below moves with it" : ""}${spec.widget && (spec.attrs || {}).frameless ? " · no frame" : ""}`}),
  S.editor ? h("div", {class: "resize-handle"}) : null);
  boxGeometry(el, spec, col, scale, fh);
  el.addEventListener("pointerdown", (e) => {
    e.stopPropagation();
    if (S.sel?.id !== spec.id) {
      S.sel = {kind: "item", id: spec.id};
      renderInspector();
      document.querySelectorAll(".js-box[data-sel]").forEach((b) => b.removeAttribute("data-sel"));
      el.setAttribute("data-sel", "");
    }
    if (!S.editor) return;
    const resizing = e.target.classList.contains("resize-handle");
    // The pointer's start (px, py) apart from the item's own grid place (x, y, w).
    const scroller = el.closest(".js-scroller");
    const start = {...clone(spec), px: e.clientX, py: e.clientY, scroll: scroller ? scroller.scrollTop : 0,
      rows: typeof spec.h === "number" ? spec.h : Math.round(el.offsetHeight / (ROW * scale))};
    const before = clone(S.layout);
    el.setPointerCapture(e.pointerId);
    let moved = false;
    const move = (ev) => {
      if (scroller) {     // near the top or bottom of the visible canvas: scroll it (the item follows)
        const r = scroller.getBoundingClientRect();
        if (ev.clientY > r.bottom - 28) scroller.scrollTop += 12;
        else if (ev.clientY < r.top + 28) scroller.scrollTop -= 12;
      }
      const scrolled = scroller ? scroller.scrollTop - start.scroll : 0;
      const dc = Math.round((ev.clientX - start.px) / col), dr = Math.round((ev.clientY - start.py + scrolled) / (ROW * scale));
      if (!dc && !dr && !moved) return;
      moved = true;
      if (resizing) {
        spec.w = Math.max(1, Math.min(GRID - spec.x, start.w + dc));
        spec.h = Math.max(1, start.rows + dr);
      } else {
        spec.x = Math.max(0, Math.min(GRID - spec.w, start.x + dc));
        spec.y = Math.max(0, start.y + dr);
      }
      showGuides(el.parentElement, snap(spec, resizing, ev.altKey, col, ROW * scale), col, ROW * scale);
      boxGeometry(el, spec, col, scale, fh);
    };
    const up = () => {
      showGuides(el.parentElement, null);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", up);
      el.removeAttribute("data-dragging");
      if (moved) { change(() => {}, {redraw: false, before}); renderInspector(); }
    };
    el.setAttribute("data-dragging", "");
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
  });
  return el;
}

/** The keyboard shortcuts, in a dialog (? or the toolbar's ?). */
const SHORTCUTS = [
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

function openShortcuts() {
  if (document.querySelector("dialog[open]")) return;
  const kbd = (k) => h("kbd", {class: `rounded border ${C.line} bg-surface-alt px-1.5 py-0.5 font-mono text-[11px] ${C.ink} dark:bg-surface-dark`, text: k});
  const dlg = h("dialog", {class: `tw m-auto w-[min(520px,calc(100vw-32px))] rounded-lg border ${C.line} bg-surface p-0 text-sm ${C.ink} shadow-2xl backdrop:bg-black/50 dark:bg-surface-dark-alt`,
    onclose: () => dlg.remove(), onclick: (e) => { if (e.target === dlg) dlg.close(); }},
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

/** Snap a box being moved (or resized) to the other canvas items' edges and centres and to the canvas's edges
 *  and middle, when one is within about 16 screen pixels (at least a grid step); Alt turns it off. Returns the lines it lines up with
 *  ({x: [cols], y: [rows]}) for showGuides. Grid units stay whole numbers. */
function snap(spec, resizing, off, colPx, rowPx) {
  const others = (lay().canvas || []).filter((o) => o !== spec);
  const tall = (o) => typeof o.h === "number";
  const xs = new Set([0, GRID / 2, GRID, ...others.flatMap((o) => [o.x, o.x + o.w, o.x + o.w / 2])]);
  const ys = new Set([0, ...others.flatMap((o) => (tall(o) ? [o.y || 0, (o.y || 0) + o.h, (o.y || 0) + o.h / 2] : [o.y || 0]))]);
  const near = (mine, lines, unitPx) => {          // the smallest whole-number move that lines one of mine up
    const reach = Math.max(1, Math.round(16 / unitPx));      // about 16 screen pixels, at least one step
    let best = null;
    for (const m of mine) for (const l of lines) {
      const d = l - m;
      if (Number.isInteger(d) && Math.abs(d) <= reach && (best === null || Math.abs(d) < Math.abs(best))) best = d;
    }
    return best;
  };
  if (!off) {
    if (resizing) {
      const dx = near([spec.x + spec.w], xs, colPx), dy = tall(spec) ? near([spec.y + spec.h], ys, rowPx) : null;
      if (dx !== null && spec.w + dx >= 1 && spec.x + spec.w + dx <= GRID) spec.w += dx;
      if (dy !== null && spec.h + dy >= 1) spec.h += dy;
    } else {
      const dx = near([spec.x, spec.x + spec.w, spec.x + spec.w / 2], xs, colPx);
      const dy = spec.h === "fill" ? null : near(tall(spec) ? [spec.y, spec.y + spec.h, spec.y + spec.h / 2] : [spec.y], ys, rowPx);
      if (dx !== null && spec.x + dx >= 0 && spec.x + spec.w + dx <= GRID) spec.x += dx;
      if (dy !== null && spec.y + dy >= 0) spec.y += dy;
    }
  }
  const mineX = resizing ? [spec.x + spec.w] : [spec.x, spec.x + spec.w, spec.x + spec.w / 2];
  const mineY = !tall(spec) ? (resizing ? [] : [spec.y]) : resizing ? [spec.y + spec.h] : [spec.y, spec.y + spec.h, spec.y + spec.h / 2];
  return {x: mineX.filter((v) => xs.has(v)), y: mineY.filter((v) => ys.has(v) && v > 0)};
}

/** Dashed lines across the canvas where the dragged box lines up (null: clear them). */
function showGuides(canvas, lines, colPx, rowPx) {
  if (!canvas) return;
  canvas.querySelectorAll(".js-guide").forEach((g) => g.remove());
  if (!lines) return;
  const line = (style) => canvas.append(h("div", {class: "js-guide pointer-events-none absolute z-[800] border-cdeepOrange", style}));
  for (const x of new Set(lines.x)) line(`left:${x * colPx}px;top:0;bottom:0;border-left-width:1px;border-left-style:dashed`);
  for (const y of new Set(lines.y)) line(`top:${y * rowPx}px;left:0;right:0;border-top-width:1px;border-top-style:dashed`);
}

function drawerEdit(side, height, wide = false) {
  const dr = lay()[side];
  const current = S.tab[side] && dr.states.some((s) => s.id === S.tab[side]) ? S.tab[side] : dr.states[0].id;
  S.tab[side] = current;
  const st = dr.states.find((s) => s.id === current);
  const small = `${C.icon} border ${C.line}`;
  const items = h("div", {class: "js-items grid min-h-16 flex-1 grid-cols-[minmax(0,1fr)] content-start gap-1.5 overflow-y-auto p-2", "data-side": side, "data-state": current},
    ...(st.items || []).map((spec, i) => {
      const move = (d) => change(() => { const a = st.items; [a[i], a[i + d]] = [a[i + d], a[i]]; });
      return h("div", {
        class: `flex cursor-pointer items-center gap-1.5 rounded border border-cprimary bg-cprimary/10 px-2 py-1.5 text-xs ${C.ink} data-[sel]:ring-2 data-[sel]:ring-cprimary`,
        "data-sel": S.sel?.id === spec.id ? "" : null, onclick: () => select_({kind: "item", id: spec.id})},
      h("span", {class: "min-w-0 flex-1 truncate", text: itemTitle(spec)}),
      S.editor && i > 0 ? h("button", {type: "button", class: small, text: "↑", title: "Up", onclick: (e) => { e.stopPropagation(); move(-1); }}) : null,
      S.editor && i < st.items.length - 1 ? h("button", {type: "button", class: small, text: "↓", title: "Down", onclick: (e) => { e.stopPropagation(); move(1); }}) : null);
    }),
    S.editor ? h("div", {class: `rounded border border-dashed ${C.line} px-2 py-3 text-center text-xs ${C.muted}`,
      text: (st.items || []).length ? "Drop more widgets here" : "Drop widgets for this state here"}) : null);
  const selected = S.sel?.kind === "drawer" && S.sel.side === side;
  return h("div", {
    class: `flex shrink-0 flex-col overflow-hidden rounded-md border ${C.line} bg-surface text-xs shadow-sm dark:bg-surface-dark-alt
      ${selected ? "ring-2 ring-cprimary" : ""}`,
    style: `width:${wide ? "calc(50% - 6px)" : `${PANEL}px`};height:${height}px`},
  h("button", {type: "button", class: `grid border-b ${C.line} px-2.5 py-1.5 text-left hover:bg-surface-alt dark:hover:bg-surface-dark`,
    title: "Drawer settings", onclick: () => select_({kind: "drawer", side})},
  h("span", {class: `font-semibold ${C.ink}`, text: `${side === "left" ? "Left" : "Right"} drawer`}),
  h("span", {class: `text-[11px] ${C.muted}`, text: `${dr.width || 380}px · ${dr.mode === "push" ? "beside" : "over"} the canvas${dr.open === false ? " · closed at first" : ""}`})),
  h("div", {class: `flex flex-wrap gap-1 border-b ${C.line} px-2 py-1.5`}, ...dr.states.map((s) => h("button", {type: "button",
    class: `rounded-full border ${C.line} px-2 py-0.5 text-[11px] ${C.ink} hover:border-cprimary aria-pressed:border-cprimary aria-pressed:bg-cprimary aria-pressed:text-on-cprimary`,
    "aria-pressed": String(s.id === current), title: s.when ? "Shown when something is selected" : "Shown when nothing is selected",
    text: stateLabel(s), onclick: () => { S.tab[side] = s.id; renderStage(); }}))),
  items);
}

async function renderPreview(stage, fw, fh, {note: withNote = true} = {}) {
  const width = Math.min(fw, Math.max(320, stage.clientWidth - 34));
  const room = stage.classList.contains("js-derived") ? document.getElementById("b-stage").clientHeight - stage.offsetTop - 24
    : stage.clientHeight - 60;
  fh = Math.min(fh, Math.max(320, room));
  const el = h("pg-dashboard", {api: API, device: S.device, class: "block h-full [--pg-font:var(--font-sans)] [--pg-accent:var(--color-cprimary)] [--pg-radius:8px]",
    params: S.tenant ? JSON.stringify({_tenant: S.tenant, _dash: S.name}) : null});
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
        onclick: () => bringBack(v)}) : null)) : null;
  fill(stage, banner, withNote ? note : null, wrap);
  try {
    const dash = await call("POST", "/dashboards/preview", v ? v.layout : S.layout, {_tenant: S.tenant || null});
    await customElements.whenDefined("pg-dashboard");
    el.setDashboard(dash);
  } catch (e) { fill(wrap, h("p", {class: `p-4 ${C.err}`, text: e.message})); }
}

// --- the inspector -------------------------------------------------------------------------------

function renderInspector() {
  const box = document.getElementById("b-inspector");
  if (folded.right) {
    const errors = S.problems.filter((p) => p.level === "error").length;
    const what = S.sel?.kind === "item" ? itemTitle(findItem(S.sel.id)?.spec || {}) : S.sel?.kind === "drawer" ? `${S.sel.side} drawer`
      : S.sel?.kind === "top" ? "Top bar" : "Settings";
    fill(box, rail("right", what, errors ? h("span", {class: pill("bad"), text: String(errors), title: `${errors} error${errors > 1 ? "s" : ""}`}) : null));
    return;
  }
  const parts = !S.sel ? dashboardSettings() : S.sel.kind === "item" ? itemSettings() : S.sel.kind === "drawer" ? drawerSettings()
    : S.sel.kind === "top" ? topSettings()
    : S.sel.kind === "history" ? historyPanel() : dashboardSettings();
  fill(box, h("div", {class: "-mb-1 flex justify-end"}, foldButton("right", "the settings")),
    S.editor ? null : h("p", {class: `mb-3 rounded-radius bg-surface-alt px-3 py-2 ${C.note} dark:bg-surface-dark`, text: "Read-only: dashboard editors change it."}),
    h("div", {class: "grid grid-cols-[minmax(0,1fr)] gap-3"}, ...parts), h("div", {id: "b-problems", class: "mt-6 grid gap-1.5"}));
  renderProblems();
  if (!S.editor) box.querySelectorAll("input, select, textarea").forEach((x) => { x.disabled = true; });
  // the Layers list follows the selection, however it was made
  const old = document.querySelector(".js-layers");
  if (old && S.mode === "edit" && !derived()) old.replaceWith(layers());
}

/** Where a problem is, in words, and the item it's about (to select it): "layouts.desktop.right/location.card.params.x"
 *  is the item "card" in the right drawer's state "location" on desktop. */
function problemPlace(where) {
  const [root, dev, spot, id] = (where || "").split(".");
  if (root !== "layouts" || !spot) return {label: where || "the dashboard"};
  if (root === "filters" || /^filters\[/.test(root)) return {label: "the dashboard's filters"};
  const place = spot === "canvas" ? "on the canvas" : spot === "top" ? "in the top bar" : spot.includes("/") ? `in the ${spot.split("/")[0]} drawer's state "${spot.split("/")[1]}"`
    : `the ${spot} drawer`;
  return {id: id && !id.startsWith("params") ? id : null, dev,
    label: `${id && spot !== "left" && spot !== "right" ? `${id} ` : ""}${place}${dev && dev !== "desktop" ? ` (${dev})` : ""}`};
}

function renderProblems() {
  const box = document.getElementById("b-problems");
  if (!box) return;
  const card = (p) => {
    const at = problemPlace(p.where);
    const go = at.id && at.dev === S.device && findItem(at.id) ? () => select_({kind: "item", id: at.id}) : null;
    return h(go ? "button" : "div", {type: go ? "button" : null, onclick: go,
      class: `w-full rounded-radius border-l-[3px] px-2.5 py-1.5 text-left text-xs ${C.ink}
        ${p.level === "warning" ? "border-cdeepOrange bg-cdeepOrange/10" : "border-danger bg-danger/10"} ${go ? "cursor-pointer hover:brightness-110" : ""}`},
    h("span", {class: `mb-0.5 block text-[11px] font-semibold ${C.muted}`, text: at.label}), p.message);
  };
  if (!S.problems.length) { fill(box); return; }
  const mine = S.sel?.kind === "item" ? S.problems.filter((p) => problemPlace(p.where).id === S.sel.id) : [];
  const rest = S.problems.filter((p) => !mine.includes(p));
  const errors = S.problems.filter((p) => p.level === "error").length, warnings = S.problems.length - errors;
  const count = [errors ? `${errors} error${errors > 1 ? "s" : ""}` : "", warnings ? `${warnings} warning${warnings > 1 ? "s" : ""}` : ""].filter(Boolean).join(", ");
  fill(box,
    mine.length ? section("p-mine", "This item's problems", ...mine.map(card)) : null,
    rest.length ? section(S.sel?.kind === "item" ? "p-rest-item" : "p-rest", mine.length ? `Elsewhere · ${rest.length}` : `Problems · ${count}`,
      ...rest.map(card)) : null);
}

const title2 = (text, sub) => [h("h2", {class: C.h2, text}), sub ? h("p", {class: `-mt-2 ${C.note}`}, ...asList(sub)) : null];
const two = (...kids) => h("div", {class: "grid grid-cols-2 gap-2"}, ...kids);

function dashboardSettings() {
  const L = S.layout;
  const basics = [
    field("Title", input({value: L.title || "", onchange: (e) => change(() => { L.title = e.target.value; })})),
    field("Description (what the host's tabs or menu may show)", h("textarea", {class: `${C.input} min-h-20 resize-y`, rows: 4,
      value: L.description || "", onchange: (e) => change(() => { L.description = e.target.value; })})),
    field("For", select({onchange: (e) => change(() => { L.audience = e.target.value; })},
      option("tenant", "Tenants (customers' pages)", L.audience === "tenant"), option("internal", "Internal (the team's tools)", L.audience === "internal"))),
    h("p", {class: `-mt-1 ${C.note}`, text: L.audience === "tenant"
      ? "Tenant-safe widgets only; the tenants its rules match see it, through tenant embeds that list it."
      : "Any widget; only internal embeds that list it show it, never a tenant."})];
  const filters = [h("p", {class: C.note, text: "Dropdowns, shown by Filters items (on the canvas, in a drawer or in the top bar). A widget parameter bound to a filter takes the chosen value."})];
  const dims = Object.keys(S.dims);
  const sources = optionSources();
  for (const [i, f] of (L.filters || []).entries()) {
    const from = filterSource(f);
    const key = f.options?.widget ? `${f.options.widget}|${f.options.param}` : "";
    filters.push(h("div", {class: `${C.card} grid gap-2`},
      two(field("Label", input({value: f.label || "", onchange: (e) => change(() => { f.label = e.target.value; })})),
        field("Id", input({value: f.id, onchange: (e) => change(() => {
          const old = f.id, id = e.target.value.trim();
          f.id = id;
          for (const dev of Object.values(S.layout.layouts)) for (const it of itemsOf(dev)) {   // follow the rename
            for (const b of Object.values(it.spec.params || {})) if (b?.filter === old) b.filter = id;
            if (Array.isArray(it.spec.filters)) it.spec.filters = it.spec.filters.map((x) => (x === old ? id : x));
          }
        })}))),
      field("Options", select({onchange: (e) => change(() => {
        const [widget, param] = e.target.value.split("|");
        if (widget) f.options = {widget, param}; else delete f.options;
      })}, option("", "Automatic", !key),
        ...sources.map((o) => option(`${o.widget}|${o.param}`, o.text, `${o.widget}|${o.param}` === key)),
        key && !sources.some((o) => `${o.widget}|${o.param}` === key) ? option(key, `${f.options.widget} · ${f.options.param}`, true) : null)),
      field("Kept to the tenant's grants in", select({onchange: (e) => change(() => { if (e.target.value) f.dimension = e.target.value; else delete f.dimension; })},
        option("", "no dimension", !f.dimension),
        ...[...new Set([...dims, f.dimension])].filter(Boolean).map((d) => option(d, d, d === f.dimension)))),
      h("p", {class: `text-xs ${from ? C.muted : "text-cdeepOrange"}`, text: from ? `Offers: ${from}.`
        : "Offers nothing yet: bind a widget parameter to it, pick its options, or a dimension."}),
      S.editor ? h("button", {type: "button", class: `${C.icon} absolute right-2 top-2`, title: "Remove this filter", "aria-label": "Remove this filter", text: "✕",
        onclick: () => change(() => { L.filters.splice(i, 1); })}) : null));
  }
  if (S.editor) filters.push(h("div", {}, h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "+ Filter", onclick: () => change(() => {
    const taken = new Set((L.filters || []).map((x) => x.id));
    let id = "filter", n = 2;
    while (taken.has(id)) id = `filter${n++}`;
    (L.filters ||= []).push({id, label: "Filter"});
  })})));
  const rules = S.layout.audience === "tenant" ? (S.dash.assignments || []).length : 0;
  return [...title2("Dashboard", "Select an item on the canvas, in a drawer or in Layers to change it."),
    section("d-basics", "Basics", ...basics),
    section("d-filters", `Filters · ${(L.filters || []).length}`, ...filters),
    section("d-who", S.layout.audience === "tenant" ? `Who sees it · ${rules} rule${rules === 1 ? "" : "s"}` : "Who sees it", ...whoSeesIt())];
}

function whoSeesIt() {
  const out = [];
  const listing = S.embeds.filter((e) => (e.dashboards || []).some((n) => n === "*" || n === S.name));
  if (S.layout.audience !== "tenant") {
    out.push(h("p", {class: C.note, text: "Internal: shown only through internal (unscoped) embeds that list it, never to a tenant."}));
  } else {
    const rules = S.dash.assignments || [];
    out.push(rules.length ? h("div", {class: `divide-y ${C.line} divide-outline dark:divide-outline-dark`}, ...rules.map((a) => h("div", {class: "flex items-center justify-between gap-2 py-2"},
      h("span", {class: `text-[13px] ${C.ink}`, text: a.describe || describe(a.rule)}),
      S.editor ? h("button", {type: "button", class: `${C.danger} ${C.small}`, text: "Remove", onclick: async () => {
        await call("DELETE", `/dashboards/${encodeURIComponent(S.name)}/rules/${a.id}`);
        await reloadRules();
      }}) : null))) : h("p", {class: C.note, text: "No rules yet: no tenant sees it."}));
    if (S.editor) out.push(ruleForm());
  }
  out.push(h("p", {class: C.note}, listing.length ? `Embeds that list it: ${listing.map((e) => e.name).join(", ")}.`
    : ["No embed lists it yet (", h("code", {class: C.code, text: `task ctl -- add-embed NAME --dashboard ${S.name}`}), ")."]));
  return out;
}

async function reloadRules() {
  const d = await call("GET", `/dashboards/${encodeURIComponent(S.name)}`);
  S.dash.assignments = d.assignments;
  renderInspector();
}

function ruleForm() {
  const tenants = select({multiple: true, size: Math.min(4, Math.max(2, S.tenants.length))},
    ...S.tenants.map((t) => option(t.tenant, `${t.name} (${t.tenant})`)));
  const provider = select({}, option("", "any provider"), ...S.providers.map((p) => option(p, p)));
  const grants = h("div", {class: "grid gap-2"});
  const addGrant = () => {
    const dim = select({class: `${C.field} flex-1`}, ...Object.keys(S.dims).map((d) => option(d, d)));
    const val = select({class: `${C.field} flex-1`});
    const refill = () => fill(val, ...(S.dims[dim.value] || []).map((v) => option(v, v)));
    dim.onchange = refill;
    refill();
    const exactly = h("input", {type: "checkbox", class: "accent-cprimary"});
    grants.append(h("div", {class: "flex flex-wrap items-center gap-1.5", "data-grant": "1"}, dim, h("span", {class: C.note, text: "has"}), val,
      h("label", {class: C.check, title: "Only tenants granted this value by name (not those granted all of the dimension)"}, exactly, "exactly"),
      h("button", {type: "button", class: C.icon, title: "Remove", "aria-label": "Remove this condition", text: "✕",
        onclick: (e) => e.currentTarget.closest("[data-grant]").remove()})));
  };
  const result = h("p", {class: "text-xs"});
  const rule = () => {
    const r = {};
    const ts = [...tenants.selectedOptions].map((o) => o.value);
    if (ts.length) r.tenants = ts;
    if (provider.value) r.provider = provider.value;
    const gs = [...grants.querySelectorAll("[data-grant]")].map((row) => {
      const [d, v] = row.querySelectorAll("select");
      return {dimension: d.value, value: v.value, ...(row.querySelector("input").checked ? {exactly: true} : {})};
    }).filter((g) => g.value);
    if (gs.length) r.grants = gs;
    return r;
  };
  const check = async () => {
    const r = await call("POST", "/dashboards/rule-check", {rule: rule()});
    result.className = `text-xs ${r.ok ? C.ink : "text-danger"}`;
    result.textContent = !r.ok ? r.problem : r.tenants.length ? `Matches now: ${r.tenants.map((t) => t.name).join(", ")}` : "Matches no current tenant.";
    return r.ok;
  };
  return h("div", {class: `${C.card} grid gap-2.5`},
    h("b", {class: `text-xs ${C.ink}`, text: "Add a rule (every condition must hold)"}),
    field("Tenants (any of)", tenants), field("Provider", provider),
    h("span", {class: C.note, text: "Granted values"}), grants,
    h("div", {class: "flex flex-wrap gap-1.5"},
      h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "+ Granted value", onclick: addGrant}),
      h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "Check", onclick: check}),
      h("button", {type: "button", class: `${C.primary} ${C.small}`, text: "Add rule", onclick: async () => {
        if (!(await check())) return;
        try { await call("POST", `/dashboards/${encodeURIComponent(S.name)}/rules`, {rule: rule()}); await reloadRules(); }
        catch (e) { result.className = "text-xs text-danger"; result.textContent = e.message; }
      }})),
    result);
}

function itemSettings() {
  const found = findItem(S.sel.id);
  if (!found) { S.sel = null; return dashboardSettings(); }
  const {spec, where} = found;
  const m = spec.widget && meta(spec.widget);
  const out = [...title2(itemTitle(spec), [h("code", {class: C.code, text: spec.widget || "filters"}),
      ` · in ${where === "canvas" ? "the canvas" : where === "top" ? "the top bar" : `the ${where.replace("/", " drawer, state ")}`}`]),
    m?.description ? h("p", {class: C.note, text: m.description}) : null,
    !m && spec.widget ? h("p", {class: C.err, text: "This widget isn't on main any more."}) : null,
    field("Item id (what other items and drawer states refer to)", input({value: spec.id, onchange: (e) => change(() => {
      const old = spec.id, id = e.target.value.trim();
      spec.id = id;
      S.sel = {kind: "item", id};
      for (const i of itemsOf(lay())) for (const b of Object.values(i.spec.params || {}))   // follow the rename
        if (b && "from" in b) b.from = Array.isArray(b.from) ? b.from.map((f) => (f === old ? id : f)) : b.from === old ? id : b.from;
      for (const side of ["left", "right"]) for (const st of lay()[side]?.states || [])
        if (st.when) st.when.from = Array.isArray(st.when.from) ? st.when.from.map((f) => (f === old ? id : f)) : st.when.from === old ? id : st.when.from;
    })}))];
  const place = [], look = [], params = [];
  if (where === "canvas") {
    const num = (k, min, max) => input({type: "number", min, max, value: spec[k], onchange: (e) => change(() => { spec[k] = Math.max(min, Math.min(max, +e.target.value || 0)); })});
    const hKind = typeof spec.h === "number" ? "rows" : spec.h;
    place.push(h("div", {class: "grid grid-cols-4 gap-2"},
      field("x (col)", num("x", 0, GRID - 1)), field("y (row)", num("y", 0, 9999)), field("w (cols)", num("w", 1, GRID)),
      field("height", select({onchange: (e) => change(() => { spec.h = e.target.value === "rows" ? 40 : e.target.value; })},
        ...[["rows", "rows"], ["fill", "fill"], ["auto", "auto"]].map(([v, t]) => option(v, t, v === hKind))))),
    h("div", {class: "grid grid-cols-4 items-end gap-2"},
      typeof spec.h === "number" ? field("h (rows)", num("h", 1, 9999)) : null, field("layer", num("z", 0, 99)),
      S.editor ? h("div", {class: "col-span-2"}, layering(spec)) : null));
  }
  if (spec.kind === "filters") params.push(...filtersPick(spec));
  if (spec.widget) {
    const A = (spec.attrs ||= {});
    const flag = (k, label) => h("label", {class: C.check}, h("input", {type: "checkbox", class: "accent-cprimary", checked: !!A[k],
      onchange: (e) => change(() => { if (e.target.checked) A[k] = true; else delete A[k]; })}), label);
    look.push(h("div", {class: "flex flex-wrap gap-4"}, flag("fill", "fill its space (maps)"), flag("frameless", "no frame")),
      two(field("Header", select({onchange: (e) => change(() => {
        if (e.target.value === "custom") A.header = (m && m.title) || spec.widget;
        else if (e.target.value) A.header = e.target.value; else delete A.header;
      })},
          option("", "the widget's title"), option("custom", "my own words", !!A.header && A.header !== "none"),
          option("none", "none", A.header === "none"))),
        field("Map buttons", select({onchange: (e) => change(() => { if (e.target.value) A["map-controls"] = e.target.value; else delete A["map-controls"]; })},
          ...["", "top-left", "top-right", "bottom-left", "bottom-right"].map((v) => option(v, v || "default (top right)", (A["map-controls"] || "") === v))))));
    // A header in the dashboard's own words (a widget's title is the gallery's: "Demo category mix")
    if (A.header && A.header !== "none")
      look.push(field("Header text", h("input", {class: C.input, value: A.header, maxlength: 80,
        onchange: (e) => change(() => { const v = e.target.value.trim(); if (v) A.header = v; else delete A.header; })})));
    params.push(...paramEditors(spec, m));
  }
  const needed = (m?.params || []).filter((q) => q.required && !(spec.params || {})[q.name] && !(spec.params || {})["*"]).length;
  if (place.length) out.push(section("i-place", "Place", ...place));
  if (look.length) out.push(section("i-look", "Look", ...look));
  if (params.length) out.push(spec.kind === "filters" ? section("i-filters", "Shows", ...params)
    : section("i-params", `Parameters${needed ? ` · ${needed} needed` : ""}`, ...params));
  if (S.editor) out.push(h("div", {class: "mt-2 flex flex-wrap gap-2"},
    h("button", {type: "button", class: `${C.btn} ${C.small}`, title: "Ctrl+D", text: "Duplicate", onclick: () => duplicate(spec.id)}),
    h("button", {type: "button", class: `${C.danger} ${C.small}`, title: "Delete", text: "Remove", onclick: () => removeItem(spec.id)})),
  h("p", {class: C.note}, "Delete removes it, Ctrl+D duplicates it, arrows move it. ",
    h("button", {type: "button", class: "text-cprimary-500 underline-offset-2 hover:underline dark:text-cprimary", text: "All shortcuts (?)",
      onclick: () => openShortcuts()})));
  return out;
}

/** A filters item's settings: which of the dashboard's filters it shows (all, or the ones ticked). */
function filtersPick(spec) {
  const all = S.layout.filters || [];
  if (!all.length) return [h("p", {class: C.note, text: "The dashboard has no filters yet: add them in the dashboard's settings (Esc), then bind widget parameters to them."})];
  const on = (f) => !Array.isArray(spec.filters) || spec.filters.includes(f.id);
  return [h("p", {class: C.note, text: "Each filter is a dropdown. Untick the ones another filters item shows (the top bar, a drawer)."}),
    h("div", {class: "flex flex-wrap gap-x-3 gap-y-1"}, ...all.map((f) => h("label", {class: C.check},
      h("input", {type: "checkbox", class: "accent-cprimary", checked: on(f), onchange: (e) => change(() => {
        const set = new Set(all.filter(on).map((x) => x.id));
        if (e.target.checked) set.add(f.id); else set.delete(f.id);
        if (set.size === all.length) delete spec.filters; else spec.filters = all.map((x) => x.id).filter((id) => set.has(id));
      })}), f.label || f.id)))];
}

function topSettings() {
  if (!lay().top) { S.sel = null; return dashboardSettings(); }
  return [...title2("Top bar", "A bar fixed across the top of the dashboard, above the canvas and the drawers. It holds filters, in a row."),
    h("p", {class: C.note, text: "Drag Filters from the palette onto it; a filters item's settings say which filters it shows. With nothing to offer, the bar is left out."}),
    S.editor ? h("div", {}, h("button", {type: "button", class: `${C.danger} ${C.small}`, text: "Remove top bar",
      onclick: () => change(() => { delete lay().top; S.sel = null; })})) : null];
}

/** Where a filter's options come from, in words (as the server works it out: dashboards.options_source). */
function filterSource(f) {
  const param = (w, n) => (meta(w)?.params || []).find((q) => q.name === n);
  if (f.options?.widget) {
    const q = param(f.options.widget, f.options.param);
    return !q ? "a parameter that isn't there" : q.choices?.length ? `${q.choices.length} choices of ${f.options.widget} · ${q.name}`
      : q.has_lookup ? `the server: ${f.options.widget} · ${q.name}'s lookup` : `${f.options.widget} · ${q.name}: no choices or lookup`;
  }
  const bound = itemsOf(lay("desktop")).flatMap((i) => Object.entries(i.spec.params || {})
    .filter(([, b]) => b?.filter === f.id).map(([n]) => ({w: i.spec.widget, q: param(i.spec.widget, n)}))).filter((x) => x.q);
  const choices = [...new Set(bound.flatMap((x) => (x.q.choices || []).map(String)))];
  if (choices.length) return `${choices.length} choices of the bound parameters${f.dimension ? `, kept to each tenant's ${f.dimension}` : ""}`;
  const lk = bound.find((x) => x.q.has_lookup);
  if (lk) return `the server: ${lk.w} · ${lk.q.name}'s lookup (each tenant's own)`;
  if (f.dimension) return `the values granted in ${f.dimension} (${(S.dims[f.dimension] || []).length} now)`;
  return null;
}

/** Widget parameters that can give a filter its options: ones with choices or a server-side lookup. */
function optionSources() {
  const out = [];
  for (const m of S.widgets.values()) {
    if (S.layout.audience === "tenant" && !m.tenant) continue;
    for (const q of m.params || []) if (q.choices?.length || q.has_lookup) out.push({widget: m.name, param: q.name,
      text: `${m.title} · ${q.label || q.name} (${q.choices?.length ? `${q.choices.length} choices` : "lookup"})`});
  }
  return out.sort((a, b) => a.text.localeCompare(b.text));
}

/** A drawer state's name where it is listed: its title or id, the default one marked once. */
function stateLabel(st) {
  const name = st.title || st.id;
  return st.when ? name : /^default$/i.test(name) ? "Default" : `${name} (default)`;
}

function layering(spec) {
  const canvas = () => lay().canvas || [];
  const zs = () => canvas().map((c) => c.z || 0);
  const step = (d) => change(() => {
    // swap places with the nearest item in front (d = 1) or behind (d = -1)
    const others = canvas().filter((c) => c !== spec).sort((a, b) => d * ((a.z || 0) - (b.z || 0)));
    const next = others.find((c) => d > 0 ? (c.z || 0) >= (spec.z || 0) : (c.z || 0) <= (spec.z || 0));
    if (!next) return;
    const z = spec.z || 0;
    spec.z = next.z || 0;
    next.z = z === spec.z ? z - d : z;
    const low = Math.min(...zs());
    if (low < 0) for (const c of canvas()) c.z = (c.z || 0) - low;      // keep layers 0 and up
  });
  const b = (text, title, onclick) => h("button", {type: "button", class: `${C.segBtn} px-2 py-1 text-xs`, text, title, onclick});
  return h("span", {class: C.seg, title: "Layer: what covers what on the canvas"},
    b("⤒", "To the front", () => change(() => { spec.z = Math.max(0, ...zs()) + 1; })),
    b("↑", "Forward", () => step(1)), b("↓", "Backward", () => step(-1)),
    b("⤓", "To the back", () => change(() => {
      for (const c of canvas()) if (c !== spec) c.z = (c.z || 0) + 1;
      spec.z = 0;
    })));
}

function paramEditors(spec, m) {
  if (!m) return [];
  const P = (spec.params ||= {});
  const out = [];
  const others = (param) => emitters(param).filter((i) => i.spec.id !== spec.id);
  const checks = (items, isOn, toggle) => h("div", {class: "flex flex-wrap gap-x-3 gap-y-1"}, ...items.map((i) =>
    h("label", {class: C.check}, h("input", {type: "checkbox", class: "accent-cprimary", checked: isOn(i), onchange: (e) => toggle(i, e.target.checked)}), i.spec.id)));
  const setOf = (v, add, id) => {
    const set = new Set(asList(v));
    if (add) set.add(id); else set.delete(id);
    return set.size === 1 ? [...set][0] : [...set];
  };
  for (const p of m.params || []) {
    const b = P[p.name];
    const mode = !b ? "" : "value" in b ? "value" : "filter" in b ? "filter" : "from" in b ? "from" : "";
    let detail = null;
    if (mode === "value") detail = (p.choices || []).length
      ? select({onchange: (e) => change(() => { b.value = e.target.value; })}, ...p.choices.map((c) => option(c, c, String(c) === String(b.value))))
      : input({value: b.value ?? "", placeholder: p.example ?? "", onchange: (e) => change(() => { b.value = e.target.value; })});
    if (mode === "filter") detail = select({onchange: (e) => change(() => { b.filter = e.target.value; })},
      ...(S.layout.filters || []).map((f) => option(f.id, f.label || f.id, f.id === b.filter)));
    if (mode === "from") {
      const srcs = others(p.name);
      detail = srcs.length ? checks(srcs, (i) => asList(b.from).includes(i.spec.id), (i, on) => change(() => { b.from = setOf(b.from, on, i.spec.id); }))
        : h("span", {class: C.note, text: `no item here emits ${p.name}`});
    }
    out.push(h("div", {class: `${C.card} grid gap-2`},
      h("div", {class: "flex items-baseline justify-between gap-2"}, h("b", {class: `text-[13px] ${C.ink}`, text: p.label || p.name}),
        h("code", {class: C.code, text: p.name}), p.required ? h("span", {class: pill(b ? "" : "warn"), text: "needed"}) : null),
      select({onchange: (e) => change(() => {
        const v = e.target.value;
        if (!v) delete P[p.name];
        else if (v === "value") P[p.name] = {value: p.default ?? (p.choices || [])[0] ?? ""};
        else if (v === "filter") P[p.name] = {filter: (S.layout.filters || [])[0]?.id || ""};
        else P[p.name] = {from: others(p.name)[0]?.spec.id || ""};
      })},
        option("", "not set", !mode),
        option("value", "a fixed value", mode === "value"),
        option("filter", "a filter's choice", mode === "filter", !(S.layout.filters || []).length),
        option("from", "what is selected in…", mode === "from", !others(p.name).length)),
      detail));
  }
  const star = P["*"];
  const any = others(null);
  if (any.length) out.push(h("div", {class: `${C.card} grid gap-2`},
    h("div", {class: "flex items-baseline justify-between gap-2"}, h("b", {class: `text-[13px] ${C.ink}`, text: "Everything selected in…"}), h("code", {class: C.code, text: "*"})),
    h("p", {class: C.note, text: "Takes every parameter those items emit that this widget accepts (a ward, or a drawn area)."}),
    checks(any, (i) => !!star && asList(star.from).includes(i.spec.id), (i, on) => change(() => {
      const from = setOf(star ? star.from : [], on, i.spec.id);
      if (!asList(from).length) delete P["*"]; else P["*"] = {from};
    }))));
  return out;
}

function drawerSettings() {
  const side = S.sel.side, dr = lay()[side];
  if (!dr) { S.sel = null; return dashboardSettings(); }
  const out = [...title2(`${side === "left" ? "Left" : "Right"} drawer`,
      "A panel at the side; what it shows (its state) follows what is selected. On a phone it becomes a bottom sheet."),
    section("r-size", "Size and place", h("div", {class: "grid grid-cols-3 gap-2"},
      field("Width (px)", input({type: "number", min: 160, max: 800, value: dr.width || 380,
        onchange: (e) => change(() => { dr.width = Math.max(160, Math.min(800, +e.target.value || 380)); })})),
      field("Sits", select({onchange: (e) => change(() => { dr.mode = e.target.value; })},
        option("overlay", "over the canvas", dr.mode !== "push"), option("push", "beside it", dr.mode === "push"))),
      field("At first", select({onchange: (e) => change(() => { dr.open = e.target.value === "open"; })},
        option("open", "open", dr.open !== false), option("closed", "closed", dr.open === false)))))];
  const states = [];
  const sources = emitters(null);
  for (const [i, st] of dr.states.entries()) {
    const isDefault = !st.when;
    const params = [...new Set(asList(st.when?.from).flatMap((f) => meta(findItem(f)?.spec.widget)?.emits || []))];
    const ticks = (items, isOn, onToggle) => h("div", {class: "flex flex-wrap gap-x-3 gap-y-1"}, ...items.map((x) =>
      h("label", {class: C.check}, h("input", {type: "checkbox", class: "accent-cprimary", checked: isOn(x), onchange: (e) => onToggle(x, e.target.checked)}), x.label)));
    const toggle = (key) => (x, on) => change(() => {
      const set = new Set(asList(st.when[key]));
      if (on) set.add(x.value); else set.delete(x.value);
      st.when[key] = set.size === 1 ? [...set][0] : [...set];
    });
    states.push(h("div", {class: `${C.card} grid gap-2`},
      two(field("Id", input({value: st.id, onchange: (e) => change(() => { const v = e.target.value.trim(); if (S.tab[side] === st.id) S.tab[side] = v; st.id = v; })})),
        field("Title (at the top)", input({value: st.title || "", onchange: (e) => change(() => { st.title = e.target.value; })}))),
      isDefault ? h("p", {class: C.note, text: "The default state: shown when nothing (else) is selected, and by the back button."})
        : h("div", {class: "grid gap-1.5"},
          h("span", {class: C.note, text: "Shown when something is selected in:"}),
          ticks(sources.map((s) => ({value: s.spec.id, label: s.spec.id})), (x) => asList(st.when.from).includes(x.value), toggle("from")),
          h("span", {class: C.note, text: "…that sets:"}),
          ticks(params.map((p) => ({value: p, label: p})), (x) => asList(st.when.param).includes(x.value), toggle("param"))),
      S.editor && !isDefault ? h("div", {}, h("button", {type: "button", class: `${C.danger} ${C.small}`, text: "Remove state",
        onclick: () => change(() => { dr.states.splice(i, 1); })})) : null));
  }
  if (S.editor) states.push(h("div", {class: "flex flex-wrap gap-2"},
    h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "+ State", disabled: !sources.length ? true : null,
      title: sources.length ? null : "Nothing on this layout emits a selection yet", onclick: () => change(() => {
        const s = sources[0];
        const taken = new Set(dr.states.map((x) => x.id));
        let id = "selected", n = 2;
        while (taken.has(id)) id = `selected${n++}`;
        dr.states.push({id, title: "", when: {from: s.spec.id, param: (meta(s.spec.widget)?.emits || [])[0]}, items: []});
        S.tab[side] = id;
      })}),
    h("button", {type: "button", class: `${C.danger} ${C.small}`, text: "Remove drawer", onclick: () => change(() => { delete lay()[side]; S.sel = null; })})));
  out.push(section("r-states", `States · ${dr.states.length}`, ...states));
  return out;
}

function historyPanel() {
  const list = h("ul", {class: `m-0 grid list-none divide-y divide-outline p-0 dark:divide-outline-dark`}, h("li", {class: `py-2 ${C.note}`, text: "Loading…"}));
  call("GET", `/dashboards/${encodeURIComponent(S.name)}/history`).then((r) => {
    fill(list, ...r.versions.map((v) => h("li", {class: "grid gap-1 py-2.5"},
      h("div", {class: "flex items-center gap-2"}, h("b", {class: C.ink, text: `v${v.version}`}),
        h("span", {class: pill(v.status === "published" ? "ok" : v.status === "draft" ? "warn" : ""), text: v.status}),
        v.version === S.version ? h("span", {class: pill(), text: "open now"}) : null),
      h("div", {class: C.note, text: `${v.by} · ${(v.at || "").slice(0, 16)}${v.note ? ` · ${v.note}` : ""}`}),
      h("div", {class: "flex flex-wrap gap-2"},
        v.version !== S.version
          ? h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "Preview",
            title: "Look at this version as it was, without publishing or editing it", onclick: () => viewVersion(v)}) : null,
        S.editor && v.status === "published" && v.version !== S.published?.version
          ? h("button", {type: "button", class: `${C.btn} ${C.small}`, text: "Publish this again", onclick: () => republish(v)}) : null,
        S.editor && v.version !== S.version
          ? h("button", {type: "button", class: `${C.btn} ${C.small}`, text: v.status === "published" ? "Edit from this one" : "Bring back as the draft",
            title: "Make this version the draft again (published stays as it is until you publish)", onclick: () => bringBack(v)}) : null))));
  }).catch((e) => fill(list, h("li", {class: `py-2 ${C.err}`, text: e.message})));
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
async function viewVersion(v) {
  try {
    const got = await call("GET", `/dashboards/${encodeURIComponent(S.name)}`, undefined, {version: v.version});
    await save();
    S.viewing = {version: v.version, status: v.status, by: v.by, at: v.at, layout: got.layout};
    S.mode = "preview";
    S.sel = null;
    render();
  } catch (e) { confirmBox(`Couldn't open v${v.version}`, h("p", {text: e.message}), [["Close", null]]); }
}

/** Publish an earlier version again (a new version); an open draft is set aside, and the dialog says so. */
function republish(v) {
  const open = S.status === "draft" && changes().length;
  confirmBox(`Publish v${v.version} again?`, [
    h("p", {text: `Embeds show v${v.version}'s layout again, as a new version.`}),
    open ? h("p", {text: `Your open draft (v${S.version}, ${changes().length} unpublished change${changes().length === 1 ? "" : "s"}) is set aside; History can bring it back.`}) : null],
  [["Cancel", null], ["Publish it again", async () => {
    await call("POST", `/dashboards/${encodeURIComponent(S.name)}/rollback`, {version: v.version});
    location.reload();
  }, "primary"]]);
}

/** Make an earlier version the draft again; an open draft is set aside first (asked). */
function bringBack(v) {
  const open = S.status === "draft" && changes().length;
  const go = async () => {
    await save();
    await call("POST", `/dashboards/${encodeURIComponent(S.name)}/restore`, {version: v.version, base: S.version});
    location.reload();
  };
  if (!open) return go();
  confirmBox(`Make v${v.version} the draft?`, [
    h("p", {text: `Your open draft (v${S.version}) changes ${changes().length} thing${changes().length === 1 ? "" : "s"}:`}), changeList(),
    h("p", {class: C.note, text: "It is set aside, not deleted: History can bring it back."})],
  [["Cancel", null], [`Use v${v.version}`, go, "primary"]]);
}

if (body.dataset.page === "dashboards") listPage();
if (body.dataset.page === "dashboard") dashboardPage();
