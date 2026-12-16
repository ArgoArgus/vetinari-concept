// The dashboard builder (gallery → Dashboards; docs/dashboards-plan.md). Two pages:
// - /dashboards: every dashboard, and a new one (blank, or a copy).
// - /d/<name>: a palette of widgets, a canvas per device type (drag, move and resize on a grid of 48 columns and
//   8px rows), left/right drawers and their states, an inspector for what is selected, a live preview (as a
//   tenant), autosaved drafts, publishing (checked against main), history and roll back, and who sees it (rules).
// Dashboard editors (Keycloak dashboard-editors or playground-admins) change things; other staff look.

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

function h(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") n.textContent = v; else if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "value") n.value = v; else if (k === "checked") n.checked = !!v;
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c !== null && c !== undefined && c !== false) n.append(c instanceof Node ? c : String(c));
  return n;
}
const clone = (x) => JSON.parse(JSON.stringify(x));
// replaceChildren writes null as the text "null": leave out the parts a page doesn't have.
const fill = (el, ...kids) => el.replaceChildren(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
const asList = (v) => (Array.isArray(v) ? v : v === null || v === undefined ? [] : [v]);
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
  let who, data;
  try { [who, data] = await Promise.all([call("GET", "/whoami"), call("GET", "/dashboards")]); }
  catch (e) { fill(tbody, h("tr", {}, h("td", {colspan: 6, class: "b-err", text: e.message}))); return; }
  const list = data.dashboards;
  fill(tbody, ...(list.length ? list.map((d) => {
    const errors = (d.problems || []).filter((p) => p.level === "error").length;
    const draft = d.latest && d.latest.status === "draft" ? `v${d.latest.version}` : "—";
    return h("tr", {},
      h("td", {}, h("a", {href: `/d/${encodeURIComponent(d.name)}`, text: d.title}), h("br"), h("code", {class: "small", text: d.name}),
        d.description ? h("div", {class: "muted small", text: d.description}) : null),
      h("td", {}, h("span", {class: `b-pill ${d.audience === "tenant" ? "ok" : ""}`, text: d.audience === "tenant" ? "tenants" : "internal"})),
      h("td", {text: d.published ? `v${d.published.version} · ${(d.published.at || "").slice(0, 16)}` : "not yet"}),
      h("td", {text: draft}),
      h("td", {class: "small"}, d.audience === "internal" ? h("span", {class: "muted", text: "internal embeds that list it"})
        : d.assignments.length ? d.assignments.map((a) => h("div", {text: a.describe})) : h("span", {class: "muted", text: "nobody yet (no rules)"})),
      h("td", {}, errors ? h("span", {class: "b-pill bad", text: `${errors} error${errors > 1 ? "s" : ""}`})
        : h("span", {class: "b-pill ok", text: "none"})));
  }) : [h("tr", {}, h("td", {colspan: 6, class: "muted", text: "No dashboards yet."}))]));
  if (!who.editor) {
    fill(document.getElementById("b-new"), h("p", {class: "muted small",
      text: "Building dashboards is for dashboard editors (ask an admin: playgroundctl dashboard-editor <you>)."}));
    return;
  }
  const name = h("input", {placeholder: "market-explorer", pattern: "[a-z][a-z0-9-]{1,62}", required: true, size: 22});
  const title = h("input", {placeholder: "Market Explorer", size: 22});
  const audience = h("select", {}, h("option", {value: "tenant", text: "Tenants (customers' pages)"}),
    h("option", {value: "internal", text: "Internal (the team's tools)"}));
  const from = h("select", {}, h("option", {value: "", text: "Blank"}), ...list.map((d) => h("option", {value: d.name, text: `A copy of ${d.title}`})));
  const err = h("span", {class: "b-err"});
  const form = h("form", {class: "b-new", onsubmit: async (e) => {
    e.preventDefault();
    err.textContent = "";
    try {
      await call("POST", "/dashboards", {name: name.value.trim(), title: title.value.trim() || null,
        audience: audience.value, from: from.value || null});
      location.href = `/d/${encodeURIComponent(name.value.trim())}`;
    } catch (x) { err.textContent = x.message; }
  }},
    h("label", {}, "Name (in the URL and the embed)", name), h("label", {}, "Title", title),
    h("label", {}, "For", audience), h("label", {}, "Start from", from),
    h("button", {class: "primary", type: "submit", text: "New dashboard"}), err);
  fill(document.getElementById("b-new"), form);
}

// --- one dashboard: state -----------------------------------------------------------------------

const S = {
  name: body.dataset.name, editor: false, widgets: new Map(), dims: {}, providers: [], tenants: [], embeds: [],
  dash: null, layout: null, version: 0, status: "draft", published: null, problems: [],
  device: "desktop", mode: "edit", sel: null, tab: {}, tenant: null, saving: "", saveTimer: null, scale: 1,
  undo: [], redo: [], geo: null, matched: [],
};
const UNDO_LIMIT = 100;
const lay = (dev = S.device) => S.layout.layouts[dev];
const derived = (dev = S.device) => !lay(dev) || !!lay(dev).derived_from;
const meta = (name) => S.widgets.get(name);
const editable = () => S.editor && S.mode === "edit";

function itemsOf(l) {   // [{spec, where}] of a device layout: canvas, then each drawer state
  const out = (l?.canvas || []).map((spec) => ({spec, where: "canvas"}));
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

/** Change the layout: redraw, and save the draft a moment later. */
function change(fn, {redraw = true, before = null} = {}) {
  if (!S.editor) return;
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
    } else {
      const [side, sid] = found.where.split("/");
      const st = lay()[side].states.find((x) => x.id === sid);
      st.items.splice(st.items.indexOf(found.spec) + 1, 0, copy);
    }
    S.sel = {kind: "item", id: copy.id};
  });
}

function keys(e) {
  if (S.mode !== "edit" || e.defaultPrevented) return;
  const t = e.target;
  if (t.closest?.("input, textarea, select, [contenteditable]")) return;   // typing in a field
  const mod = e.ctrlKey || e.metaKey;
  if (mod && e.key.toLowerCase() === "z") { e.preventDefault(); undoRedo(!e.shiftKey); return; }
  if (mod && e.key.toLowerCase() === "y") { e.preventDefault(); undoRedo(false); return; }
  if (e.key === "Escape") {
    document.querySelectorAll(".b-pop").forEach((x) => { x.hidden = true; });
    if (S.sel) { S.sel = null; renderStage(); renderInspector(); }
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
  if (S.sel === null || S.sel?.kind !== "item") renderProblems();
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
    S.problems = d.problems || [];
    S.matched = d.matched || [];
    for (const m of w.widgets) S.widgets.set(m.name, m);
    S.dims = dims.dimensions || {};
    S.providers = dims.providers || [];
    S.tenants = (tenants.tenants || []).filter((t) => t.current);
    S.embeds = embeds;
  } catch (e) {
    fill(document.getElementById("b-toolbar"), h("span", {class: "b-err", text: e.message}));
    return;
  }
  window.addEventListener("resize", () => renderStage());
  document.addEventListener("keydown", keys);
  window.addEventListener("beforeunload", (e) => { if (S.saving === "unsaved" || S.saving === "saving") e.preventDefault(); });
  render();
}

function render() {
  // Preview gives the dashboard the whole width (the palette and the inspector are for editing).
  document.querySelector(".b-work")?.classList.toggle("previewing", S.mode === "preview");
  if (S.tenant === null) S.tenant = S.layout.audience === "tenant" ? (S.matched[0] || "") : "";
  renderToolbar(); renderPalette(); renderStage(); renderInspector();
}

function status() {
  const el = document.getElementById("b-save");
  if (!el) return;
  const s = S.saving;
  el.className = `b-status ${s.startsWith("error") ? "bad" : ""}`;
  el.textContent = !S.editor ? "read-only (dashboard editors change it)" : s === "unsaved" ? "Unsaved changes…"
    : s === "saving" ? "Saving…" : s.startsWith("error") ? `Not saved: ${s.slice(7)}`
    : s === "saved" ? `Draft v${S.version} saved` : S.status === "published" ? "Up to date" : `Draft v${S.version}`;
  const ver = document.getElementById("b-ver");
  if (ver) fill(ver, ...versionPills());
}

function versionPills() {
  const errors = S.problems.filter((p) => p.level === "error").length;
  return [
    S.published ? h("span", {class: "b-pill ok", text: `published v${S.published.version}`}) : h("span", {class: "b-pill", text: "not published"}),
    S.status === "draft" && (!S.published || S.version > S.published.version) ? h("span", {class: "b-pill warn", text: `draft v${S.version}`}) : null,
    errors ? h("span", {class: "b-pill bad", text: `${errors} error${errors > 1 ? "s" : ""}`}) : null,
  ];
}

function renderToolbar() {
  const seg = (items, current, onPick) => h("span", {class: "b-seg"}, ...items.map(([v, text]) =>
    h("button", {type: "button", "aria-pressed": String(v === current), text, onclick: () => onPick(v)})));
  const note = h("input", {placeholder: "What changed (optional)", "aria-label": "What changed"});
  const publishErr = h("div", {class: "b-err"});
  const tenantSel = h("select", {"aria-label": "Preview as", onchange: (e) => { S.tenant = e.target.value; renderStage(); }},
    h("option", {value: "", text: "Preview as: staff (no tenant)"}),
    ...S.tenants.map((t) => h("option", {value: t.tenant, text: `as ${t.name}`, selected: t.tenant === S.tenant})));
  fill(document.getElementById("b-toolbar"), 
    h("a", {href: "/dashboards", class: "small", text: "← Dashboards"}),
    h("h1", {text: S.layout.title || S.name}), h("code", {class: "small", text: S.name}),
    h("span", {class: `b-pill ${S.layout.audience === "tenant" ? "ok" : ""}`, text: S.layout.audience === "tenant" ? "for tenants" : "internal"}),
    h("span", {id: "b-ver"}, ...versionPills()),
    h("span", {class: "grow"}),
    seg(DEVICES.map((d) => [d, d[0].toUpperCase() + d.slice(1)]), S.device, (d) => { S.device = d; S.sel = null; render(); }),
    seg([["edit", "Edit"], ["preview", "Preview"]], S.mode, async (m) => { await save(); S.mode = m; render(); }),
    S.mode === "preview" && S.layout.audience === "tenant" ? tenantSel : null,
    h("span", {id: "b-save", class: "b-status"}),
    h("button", {type: "button", class: "ghost", text: "History", onclick: () => { S.sel = {kind: "history"}; renderInspector(); renderStage(); }}),
    S.editor ? h("span", {class: "b-publish"},
      h("button", {type: "button", class: "primary", text: "Publish…", "aria-expanded": "false", onclick: (e) => {
        const panel = e.currentTarget.nextElementSibling;
        panel.hidden = !panel.hidden;
        e.currentTarget.setAttribute("aria-expanded", String(!panel.hidden));
        if (!panel.hidden) note.focus();
      }}),
      h("div", {class: "b-pop", hidden: true},
        h("b", {text: "Publish the draft"}),
        h("p", {class: "muted small", text: "Embeds show it within a minute. It's checked against the widgets on main first."}),
        note,
        h("div", {class: "b-row"},
          h("button", {type: "button", class: "primary", text: "Publish", onclick: async (e) => {
            publishErr.textContent = "";
            await save();
            try {
              const r = await call("POST", `/dashboards/${encodeURIComponent(S.name)}/publish`, {version: S.version, note: note.value});
              S.published = {version: r.version, note: note.value};
              S.status = "published";
              S.problems = r.problems;
              note.value = "";
              e.target.closest(".b-pop").hidden = true;
              status();
              renderInspector();
            } catch (x) {
              if (x.problems) { S.problems = x.problems; S.sel = null; renderInspector(); }
              publishErr.textContent = x.message;
            }
          }}),
          h("button", {type: "button", class: "ghost", text: "Cancel", onclick: (e) => { e.target.closest(".b-pop").hidden = true; }})),
        publishErr)) : null);
  status();
}

// --- the palette ------------------------------------------------------------------------------------

function renderPalette() {
  const box = document.getElementById("b-palette");
  if (S.mode !== "edit" || derived()) {
    fill(box, h("p", {class: "muted small", text: S.mode !== "edit" ? "Previewing: switch to Edit to change it."
      : "This device follows the desktop layout: lay it out by hand to change it."}));
    return;
  }
  const q = h("input", {type: "search", placeholder: "Search widgets…", "aria-label": "Search widgets"});
  const list = h("div");
  const draw = () => {
    const term = q.value.trim().toLowerCase();
    const groups = new Map();
    for (const m of S.widgets.values()) {
      if (term && ![m.name, m.title, m.category, ...(m.tags || [])].join(" ").toLowerCase().includes(term)) continue;
      if (!groups.has(m.category || "Other")) groups.set(m.category || "Other", []);
      groups.get(m.category || "Other").push(m);
    }
    fill(list, 
      h("div", {class: "b-cat", text: "Layout"}),
      palItem({kind: "filters"}, "Filters panel", "chips for the dashboard's filters"),
      ...[...groups.entries()].sort().flatMap(([cat, ms]) => [h("div", {class: "b-cat", text: cat}),
        ...ms.sort((a, b) => a.title.localeCompare(b.title)).map((m) => {
          const off = S.layout.audience === "tenant" && !m.tenant;
          return palItem({widget: m.name}, m.title, off ? "internal only: not on a tenant dashboard" : `${m.name}${m.kind ? ` · ${m.kind}` : ""}`, off);
        })]));
  };
  q.oninput = draw;
  draw();
  fill(box, h("div", {class: "b-cat", text: "Layers"}), layers(), h("div", {class: "b-cat", text: "Add"}), q,
    S.editor ? h("p", {class: "muted small", text: "Drag onto the canvas or into a drawer, or click to add."}) : null, list);
}

/** Every item of this layout, front to back, then each drawer's states: select one even when it's covered. */
function layers() {
  const L = lay();
  const row = (spec, depth = 0) => {
    const m = spec.widget && meta(spec.widget);
    return h("div", {class: `b-layer ${S.sel?.id === spec.id ? "sel" : ""}`, style: `padding-left:${8 + depth * 12}px`, role: "button",
      tabindex: "0", title: spec.id, onclick: () => { S.sel = {kind: "item", id: spec.id}; renderStage(); renderInspector(); }},
    h("span", {text: spec.kind === "filters" ? "Filters" : m?.title || spec.widget}), h("code", {text: spec.id}),
    S.editor ? h("button", {type: "button", class: "b-x", title: `Remove ${spec.id}`, "aria-label": `Remove ${spec.id}`, text: "✕",
      onclick: (e) => { e.stopPropagation(); removeItem(spec.id); }}) : null);
  };
  // Front first: a higher layer, or on the same layer the later one (it's drawn over the earlier).
  const canvas = (L.canvas || []).map((c, i) => [c, i]).sort((a, b) => (b[0].z || 0) - (a[0].z || 0) || b[1] - a[1]).map(([c]) => c);
  const out = [h("div", {class: "b-layer-group", text: "Canvas (front first)"}), ...canvas.map((c) => row(c))];
  if (!canvas.length) out.push(h("div", {class: "muted small b-layer-empty", text: "Nothing yet"}));
  for (const side of ["left", "right"]) {
    if (!L[side]) continue;
    out.push(h("button", {type: "button", class: `b-layer b-layer-group ${S.sel?.kind === "drawer" && S.sel.side === side ? "sel" : ""}`,
      text: `${side === "left" ? "Left" : "Right"} drawer`, onclick: () => { S.sel = {kind: "drawer", side}; renderStage(); renderInspector(); }}));
    for (const st of L[side].states) {
      out.push(h("div", {class: "b-layer-state", text: stateLabel(st)}));
      for (const it of st.items || []) out.push(row(it, 1));
    }
  }
  return h("div", {class: "b-layers"}, ...out);
}

function palItem(spec, title, sub, off = false) {
  const item = h("div", {class: "b-pal", "aria-disabled": off ? "true" : null, title: off ? sub : `Drag ${title} onto the canvas or into a drawer`},
    h("span", {class: "t", text: title}), h("small", {text: sub}),
    !off && S.editor ? h("button", {type: "button", class: "b-add", title: `Add ${title} to the canvas`, "aria-label": `Add ${title} to the canvas`,
      text: "+", onclick: (e) => { e.stopPropagation(); addToCanvas(spec, 0, nextFreeRow()); }}) : null);
  if (!off && S.editor) item.addEventListener("pointerdown", (e) => { if (!e.target.closest(".b-add")) dragNew(e, spec, title); });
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
    return under?.closest(".b-items[data-side]") || under?.closest(".b-canvas") || null;
  };
  const move = (ev) => {
    if (!ghost) {
      if (Math.hypot(ev.clientX - start[0], ev.clientY - start[1]) < 6) return;
      ghost = h("div", {class: "b-ghost", text: title});
      document.body.append(ghost);
      document.body.classList.add("b-dragging");
    }
    ghost.style.transform = `translate(${ev.clientX + 12}px, ${ev.clientY + 12}px)`;
    const t = find(ev.clientX, ev.clientY);
    if (t !== target) { target?.classList.remove("b-drop"); t?.classList.add("b-drop"); target = t; }
  };
  const up = (ev) => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    window.removeEventListener("pointercancel", up);
    document.body.classList.remove("b-dragging");
    ghost?.remove();
    target?.classList.remove("b-drop");
    if (!ghost || !target || ev.type === "pointercancel") return;
    if (target.matches(".b-canvas")) {
      const r = target.getBoundingClientRect();
      addToCanvas(spec, Math.round((ev.clientX - r.left) / S.geo.col), Math.round((ev.clientY - r.top) / S.geo.row));
    } else addToState(target.dataset.side, target.dataset.state, spec);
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
  if (map) return {w: GRID, h: "fill", attrs: {fill: true, frameless: true, header: "none", "map-controls": "bottom-left"}};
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
  const bar = h("div", {class: "b-stagebar"});
  const parts = [bar];
  if (derived()) {
    parts.push(h("div", {class: "b-note"},
      h("b", {text: `${S.device[0].toUpperCase() + S.device.slice(1)}: follows the desktop layout. `}),
      "The canvas stacks (full-height items fill what is left) and drawers become bottom sheets; Preview shows it. ",
      S.editor ? h("button", {type: "button", text: "Lay it out by hand", onclick: () => change(() => {
        S.layout.layouts[S.device] = clone(lay("desktop"));
      })}) : null));
    // What it looks like now: the dashboard itself at this device's size.
    const live = h("div", {class: "b-derived"});
    parts.push(live);
    fill(stage, ...parts);
    renderPreview(live, fw, fh, {note: false});
    return;
  }
  if (S.device !== "desktop" && S.editor)
    bar.append(h("button", {type: "button", class: "ghost", text: "Follow the desktop layout again",
      onclick: () => change(() => { S.layout.layouts[S.device] = {derived_from: "desktop"}; S.sel = null; })}));
  for (const side of ["left", "right"]) if (S.editor && !lay()[side])
    bar.append(h("button", {type: "button", text: `+ ${side === "left" ? "Left" : "Right"} drawer`, onclick: () => change(() => {
      lay()[side] = {width: 380, mode: "overlay", open: true, states: [{id: "default", title: "", when: null, items: []}]};
      S.sel = {kind: "drawer", side};
    })}));
  if (lay().left || lay().right)
    bar.append(h("label", {class: "b-toggle"}, h("input", {type: "checkbox", checked: !!S.hideDrawers,
      onchange: (e) => { S.hideDrawers = e.target.checked; renderStage(); }}), "Hide drawers (to arrange the canvas under them)"));
  bar.append(h("span", {class: "muted small b-gridnote", text: `${GRID} columns · rows of ${ROW}px · ${fw}×${fh}`}));

  const availW = Math.max(320, stage.clientWidth - 34);
  const availH = Math.max(240, stage.clientHeight - 80);
  const scale = (S.scale = Math.min(1, availW / fw, availH / fh));
  const col = (fw / GRID) * scale;
  S.geo = {col, row: ROW * scale};
  const frame = h("div", {class: "b-frame", style: `width:${fw * scale}px;height:${fh * scale}px`});
  const canvas = h("div", {class: "b-canvas", style: `--col:${col}px;--row8:${ROW * 4 * scale}px`});
  frame.append(canvas);
  canvas.addEventListener("pointerdown", (e) => { if (e.target === canvas) { S.sel = null; renderStage(); renderInspector(); } });
  for (const spec of lay().canvas || []) canvas.append(box(spec, col, scale, fh));
  if (!S.hideDrawers) for (const side of ["left", "right"]) if (lay()[side]) frame.append(drawerEdit(side, scale));
  parts.push(frame);
  fill(stage, ...parts);
}

function boxGeometry(el, spec, col, scale, fh) {
  el.style.left = `${spec.x * col}px`;
  el.style.width = `${spec.w * col}px`;
  el.style.top = `${spec.y * ROW * scale}px`;
  el.style.height = spec.h === "fill" ? `${fh * scale - spec.y * ROW * scale}px` : spec.h === "auto" ? `${12 * ROW * scale}px`
    : `${spec.h * ROW * scale}px`;
  el.style.zIndex = String(spec.z || 0);
}

function box(spec, col, scale, fh) {
  const m = spec.widget && meta(spec.widget);
  const gone = spec.widget && (!m || (S.layout.audience === "tenant" && !m.tenant));
  const el = h("div", {class: `b-box ${spec.kind === "filters" ? "filters" : ""} ${spec.h === "auto" ? "auto" : ""} ${gone ? "gone" : ""} ${S.sel?.id === spec.id ? "sel" : ""}`},
    h("b", {text: spec.kind === "filters" ? "Filters" : m?.title || spec.widget}),
    h("code", {text: `${spec.id}${spec.h === "fill" ? " · fills" : spec.h === "auto" ? " · auto height" : ""}`}),
    S.editor ? h("div", {class: "b-resize"}) : null);
  boxGeometry(el, spec, col, scale, fh);
  el.addEventListener("pointerdown", (e) => {
    e.stopPropagation();
    if (S.sel?.id !== spec.id) { S.sel = {kind: "item", id: spec.id}; renderInspector(); document.querySelectorAll(".b-box.sel").forEach((b) => b.classList.remove("sel")); el.classList.add("sel"); }
    if (!S.editor) return;
    const resizing = e.target.classList.contains("b-resize");
    // The pointer's start (px, py) apart from the item's own grid place (x, y, w).
    const start = {...clone(spec), px: e.clientX, py: e.clientY,
      rows: typeof spec.h === "number" ? spec.h : Math.round(el.offsetHeight / (ROW * scale))};
    el.setPointerCapture(e.pointerId);
    let moved = false;
    const move = (ev) => {
      const dc = Math.round((ev.clientX - start.px) / col), dr = Math.round((ev.clientY - start.py) / (ROW * scale));
      if (!dc && !dr && !moved) return;
      moved = true;
      if (resizing) {
        spec.w = Math.max(1, Math.min(GRID - spec.x, start.w + dc));
        spec.h = Math.max(1, start.rows + dr);
      } else {
        spec.x = Math.max(0, Math.min(GRID - spec.w, start.x + dc));
        spec.y = Math.max(0, start.y + dr);
      }
      boxGeometry(el, spec, col, scale, FRAME[S.device][1]);
    };
    const up = () => {
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", up);
      el.classList.remove("dragging");
      if (moved) { change(() => {}, {redraw: false}); renderInspector(); }
    };
    el.classList.add("dragging");
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
  });
  return el;
}

function drawerEdit(side, scale) {
  const dr = lay()[side];
  const current = S.tab[side] && dr.states.some((s) => s.id === S.tab[side]) ? S.tab[side] : dr.states[0].id;
  S.tab[side] = current;
  const st = dr.states.find((s) => s.id === current);
  const items = h("div", {class: "b-items", "data-side": side, "data-state": current},
    ...(st.items || []).map((spec, i) => {
      const m = spec.widget && meta(spec.widget);
      const move = (d) => change(() => { const a = st.items; [a[i], a[i + d]] = [a[i + d], a[i]]; });
      return h("div", {class: `b-card ${S.sel?.id === spec.id ? "sel" : ""}`, onclick: () => { S.sel = {kind: "item", id: spec.id}; renderStage(); renderInspector(); }},
        h("span", {text: spec.kind === "filters" ? "Filters" : m?.title || spec.widget}),
        S.editor && i > 0 ? h("button", {type: "button", text: "↑", title: "Up", onclick: (e) => { e.stopPropagation(); move(-1); }}) : null,
        S.editor && i < st.items.length - 1 ? h("button", {type: "button", text: "↓", title: "Down", onclick: (e) => { e.stopPropagation(); move(1); }}) : null);
    }),
    S.editor ? h("div", {class: "b-hint", text: (st.items || []).length ? "Drop more widgets here" : "Drop widgets for this state here"}) : null);
  return h("div", {class: `b-drawer ${side} ${S.sel?.kind === "drawer" && S.sel.side === side ? "sel" : ""}`,
    style: `width:${Math.max(150, (dr.width || 380) * scale)}px`},
    h("header", {text: `${side === "left" ? "Left" : "Right"} drawer · ${dr.mode || "overlay"}`, title: "Drawer settings",
      onclick: () => { S.sel = {kind: "drawer", side}; renderStage(); renderInspector(); }}),
    h("div", {class: "b-tabs"}, ...dr.states.map((s) => h("button", {type: "button", "aria-pressed": String(s.id === current),
      title: s.when ? "Shown when something is selected" : "Shown when nothing is selected",
      text: stateLabel(s), onclick: () => { S.tab[side] = s.id; renderStage(); }}))),
    items);
}

async function renderPreview(stage, fw, fh, {note: withNote = true} = {}) {
  const width = Math.min(fw, Math.max(320, stage.clientWidth - 34));
  const room = stage.classList.contains("b-derived") ? document.getElementById("b-stage").clientHeight - stage.offsetTop - 24
    : stage.clientHeight - 60;
  fh = Math.min(fh, Math.max(320, room));
  const el = h("pg-dashboard", {api: API, device: S.device,
    params: S.tenant ? JSON.stringify({_tenant: S.tenant, _dash: S.name}) : null});
  const wrap = h("div", {class: "b-preview", style: `width:${width}px;height:${fh}px`}, el);
  const note = h("p", {class: "muted small", text: S.tenant
    ? `As ${S.tenants.find((t) => t.tenant === S.tenant)?.name || S.tenant} would see it if it were assigned to them (their own data only).`
    : "As staff see it: no tenant, every row."});
  fill(stage, withNote ? note : null, wrap);
  try {
    const dash = await call("POST", "/dashboards/preview", S.layout, {_tenant: S.tenant || null});
    await customElements.whenDefined("pg-dashboard");
    el.setDashboard(dash);
  } catch (e) { fill(wrap, h("p", {class: "b-err", style: "padding:16px", text: e.message})); }
}

// --- the inspector -------------------------------------------------------------------------------

function renderInspector() {
  const box = document.getElementById("b-inspector");
  const parts = !S.sel ? dashboardSettings() : S.sel.kind === "item" ? itemSettings() : S.sel.kind === "drawer" ? drawerSettings()
    : S.sel.kind === "history" ? historyPanel() : dashboardSettings();
  fill(box, S.editor ? null : h("p", {class: "b-readonly", text: "Read-only: dashboard editors change it."}), ...parts, h("div", {id: "b-problems"}));
  renderProblems();
  if (!S.editor) box.querySelectorAll("input, select, textarea, button.edit").forEach((x) => { x.disabled = true; });
  // the Layers list follows the selection, however it was made
  const old = document.querySelector(".b-layers");
  if (old && S.mode === "edit" && !derived()) old.replaceWith(layers());
}

function renderProblems() {
  const box = document.getElementById("b-problems");
  if (!box) return;
  box.className = "b-problems";
  fill(box, ...(S.problems.length ? [h("h3", {text: "Problems"}),
    ...S.problems.map((p) => h("div", {class: `b-problem ${p.level}`}, h("code", {text: p.where || "the dashboard"}), p.message))] : []));
}

const field = (label, input) => h("label", {class: "b-field"}, h("span", {text: label}), input);

function dashboardSettings() {
  const L = S.layout;
  const out = [h("h2", {text: "Dashboard"}), h("p", {class: "muted small", text: "Select an item or a drawer to change it."}),
    field("Title", h("input", {value: L.title || "", onchange: (e) => change(() => { L.title = e.target.value; })})),
    field("Description (what the host's tabs or menu may show)", h("textarea", {rows: 4, value: L.description || "",
      onchange: (e) => change(() => { L.description = e.target.value; })})),
    field("For", h("select", {onchange: (e) => change(() => { L.audience = e.target.value; })},
      h("option", {value: "tenant", text: "Tenants (customers' pages)", selected: L.audience === "tenant"}),
      h("option", {value: "internal", text: "Internal (the team's tools)", selected: L.audience === "internal"}))),
    h("p", {class: "muted small b-help", text: L.audience === "tenant"
      ? "Tenant-safe widgets only; the tenants its rules match see it, through tenant embeds that list it."
      : "Any widget; only internal embeds that list it show it, never a tenant."}),
    h("h3", {text: "Filters"}),
    h("p", {class: "muted small", text: "Chips in a Filters panel: a widget parameter bound to a filter takes the chosen value. The choices are the parameter's, kept to each tenant's grants in the dimension."})];
  const dims = Object.keys(S.dims);
  for (const [i, f] of (L.filters || []).entries()) {
    out.push(h("div", {class: "b-filter"},
      h("div", {class: "b-two"},
        h("label", {}, "label", h("input", {value: f.label || "", onchange: (e) => change(() => { f.label = e.target.value; })})),
        h("label", {}, "id", h("input", {value: f.id, onchange: (e) => change(() => { f.id = e.target.value.trim(); })}))),
      h("label", {class: "b-one"}, "choices from the grant dimension", h("select", {onchange: (e) => change(() => { f.dimension = e.target.value; })},
        ...[...new Set([...dims, f.dimension])].filter(Boolean).map((d) => h("option", {value: d, text: d, selected: d === f.dimension})))),
      S.editor ? h("button", {type: "button", class: "b-x", title: "Remove this filter", "aria-label": "Remove this filter", text: "✕",
        onclick: () => change(() => { L.filters.splice(i, 1); })}) : null));
  }
  if (S.editor) out.push(h("button", {type: "button", text: "+ Filter", onclick: () => change(() => {
    const d = dims[0] || "region";
    (L.filters ||= []).push({id: d.replace(/_.*/, "").slice(0, 20) || "filter", label: d.replace(/_/g, " "), dimension: d});
  })}));
  out.push(...whoSeesIt());
  return out;
}

function whoSeesIt() {
  const out = [h("h3", {text: "Who sees it"})];
  const listing = S.embeds.filter((e) => (e.dashboards || []).some((n) => n === "*" || n === S.name));
  if (S.layout.audience !== "tenant") {
    out.push(h("p", {class: "small", text: "Internal: shown only through internal (unscoped) embeds that list it, never to a tenant."}));
  } else {
    const rules = (S.dash.assignments || []);
    out.push(rules.length ? h("div", {}, ...rules.map((a) => h("div", {class: "b-rule"}, h("span", {text: a.describe || describe(a.rule)}),
      S.editor ? h("button", {type: "button", class: "ghost danger", text: "Remove", onclick: async () => {
        await call("DELETE", `/dashboards/${encodeURIComponent(S.name)}/rules/${a.id}`);
        await reloadRules();
      }}) : null))) : h("p", {class: "muted small", text: "No rules yet: no tenant sees it."}));
    if (S.editor) out.push(ruleForm());
  }
  out.push(h("p", {class: "muted small", text: listing.length
    ? `Embeds that list it: ${listing.map((e) => e.name).join(", ")}.`
    : `No embed lists it yet (task ctl -- add-embed NAME --dashboard ${S.name}).`}));
  return out;
}

async function reloadRules() {
  const d = await call("GET", `/dashboards/${encodeURIComponent(S.name)}`);
  S.dash.assignments = d.assignments;
  renderInspector();
}

function ruleForm() {
  const tenants = h("select", {multiple: true, size: Math.min(4, Math.max(2, S.tenants.length))},
    ...S.tenants.map((t) => h("option", {value: t.tenant, text: `${t.name} (${t.tenant})`})));
  const provider = h("select", {}, h("option", {value: "", text: "any provider"}), ...S.providers.map((p) => h("option", {value: p, text: p})));
  const grants = h("div");
  const addGrant = () => {
    const dim = h("select", {}, ...Object.keys(S.dims).map((d) => h("option", {value: d, text: d})));
    const val = h("select");
    const fill = () => fill(val, ...(S.dims[dim.value] || []).map((v) => h("option", {value: v, text: v})));
    dim.onchange = fill; fill();
    const exactly = h("input", {type: "checkbox"});
    grants.append(h("div", {class: "b-row", "data-grant": "1"}, dim, h("span", {text: "has"}), val,
      h("label", {title: "Only tenants granted this value by name (not those granted all of the dimension)"}, exactly, "exactly"),
      h("button", {type: "button", class: "ghost", text: "✕", onclick: (e) => e.target.closest(".b-row").remove()})));
  };
  const result = h("p", {class: "small"});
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
    result.className = `small ${r.ok ? "" : "b-err"}`;
    result.textContent = !r.ok ? r.problem : r.tenants.length ? `Matches now: ${r.tenants.map((t) => t.name).join(", ")}` : "Matches no current tenant.";
    return r.ok;
  };
  return h("div", {class: "b-state"},
    h("b", {class: "small", text: "Add a rule (every condition must hold)"}),
    field("Tenants (any of)", tenants), field("Provider", provider),
    h("span", {class: "small muted", text: "Granted values"}), grants,
    h("div", {class: "b-row"},
      h("button", {type: "button", text: "+ Granted value", onclick: addGrant}),
      h("button", {type: "button", text: "Check", onclick: check}),
      h("button", {type: "button", class: "primary", text: "Add rule", onclick: async () => {
        if (!(await check())) return;
        try { await call("POST", `/dashboards/${encodeURIComponent(S.name)}/rules`, {rule: rule()}); await reloadRules(); }
        catch (e) { result.className = "small b-err"; result.textContent = e.message; }
      }})),
    result);
}

function itemSettings() {
  const found = findItem(S.sel.id);
  if (!found) { S.sel = null; return dashboardSettings(); }
  const {spec, where} = found;
  const m = spec.widget && meta(spec.widget);
  const out = [h("h2", {text: spec.kind === "filters" ? "Filters panel" : m?.title || spec.widget}),
    h("p", {class: "muted small"}, h("code", {text: spec.widget || "filters"}), ` · in ${where === "canvas" ? "the canvas" : `the ${where.replace("/", " drawer, state ")}`}`),
    m?.description ? h("p", {class: "muted small", text: m.description}) : null,
    !m && spec.widget ? h("p", {class: "b-err", text: "This widget isn't on main any more."}) : null,
    field("Item id (what other items and drawer states refer to)", h("input", {value: spec.id, onchange: (e) => change(() => {
      const old = spec.id, id = e.target.value.trim();
      spec.id = id;
      S.sel = {kind: "item", id};
      for (const i of itemsOf(lay())) for (const b of Object.values(i.spec.params || {}))   // follow the rename
        if (b && "from" in b) b.from = Array.isArray(b.from) ? b.from.map((f) => (f === old ? id : f)) : b.from === old ? id : b.from;
      for (const side of ["left", "right"]) for (const st of lay()[side]?.states || [])
        if (st.when) st.when.from = Array.isArray(st.when.from) ? st.when.from.map((f) => (f === old ? id : f)) : st.when.from === old ? id : st.when.from;
    })}))];
  if (where === "canvas") {
    const num = (k, min, max) => h("input", {type: "number", min, max, value: spec[k], onchange: (e) => change(() => { spec[k] = Math.max(min, Math.min(max, +e.target.value || 0)); })});
    const hKind = typeof spec.h === "number" ? "rows" : spec.h;
    out.push(h("h3", {text: "Place"}), h("div", {class: "b-grid4"},
      h("label", {}, "x (col)", num("x", 0, GRID - 1)), h("label", {}, "y (row)", num("y", 0, 9999)),
      h("label", {}, "w (cols)", num("w", 1, GRID)),
      h("label", {}, "height", h("select", {onchange: (e) => change(() => { spec.h = e.target.value === "rows" ? 40 : e.target.value; })},
        ...[["rows", "rows"], ["fill", "fill"], ["auto", "auto"]].map(([v, t]) => h("option", {value: v, text: t, selected: v === hKind}))))),
      typeof spec.h === "number" ? h("div", {class: "b-grid4"}, h("label", {}, "h (rows)", num("h", 1, 9999)),
        h("label", {}, "layer", num("z", 0, 99))) : h("div", {class: "b-grid4"}, h("label", {}, "layer", num("z", 0, 99))));
  }
  if (spec.widget) {
    const A = (spec.attrs ||= {});
    const flag = (k, label) => h("label", {}, h("input", {type: "checkbox", checked: !!A[k], onchange: (e) => change(() => { if (e.target.checked) A[k] = true; else delete A[k]; })}), label);
    out.push(h("h3", {text: "Look"}), h("div", {class: "b-checks"}, flag("fill", "fill its space (maps)"), flag("frameless", "no frame")),
      h("div", {class: "b-grid4", style: "grid-template-columns:1fr 1fr"},
        h("label", {}, "header", h("select", {onchange: (e) => change(() => { if (e.target.value) A.header = e.target.value; else delete A.header; })},
          h("option", {value: "", text: "the widget's title"}), h("option", {value: "none", text: "none", selected: A.header === "none"}))),
        h("label", {}, "map buttons", h("select", {onchange: (e) => change(() => { if (e.target.value) A["map-controls"] = e.target.value; else delete A["map-controls"]; })},
          ...["", "top-left", "top-right", "bottom-left", "bottom-right"].map((v) => h("option", {value: v, text: v || "default (top right)", selected: (A["map-controls"] || "") === v}))))));
    out.push(h("h3", {text: "Parameters"}), ...paramEditors(spec, m));
  }
  if (S.editor) out.push(h("div", {class: "b-row", style: "margin-top:14px"},
    where === "canvas" ? layering(spec) : null,
    h("button", {type: "button", title: "Ctrl+D", text: "Duplicate", onclick: () => duplicate(spec.id)}),
    h("button", {type: "button", class: "danger", title: "Delete", text: "Remove", onclick: () => removeItem(spec.id)})),
    h("p", {class: "muted small b-keys", text: "Keys: Delete removes · Ctrl+D duplicates · arrows move (Shift: 4) · Ctrl+Z undoes · Esc deselects"}));
  return out;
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
  return h("span", {class: "b-seg b-layering", title: "Layer: what covers what on the canvas"},
    h("button", {type: "button", text: "⤒ Front", onclick: () => change(() => { spec.z = Math.max(0, ...zs()) + 1; })}),
    h("button", {type: "button", text: "↑", title: "Forward", onclick: () => step(1)}),
    h("button", {type: "button", text: "↓", title: "Backward", onclick: () => step(-1)}),
    h("button", {type: "button", text: "⤓ Back", onclick: () => change(() => {
      for (const c of canvas()) if (c !== spec) c.z = (c.z || 0) + 1;
      spec.z = 0;
    })}));
}

function paramEditors(spec, m) {
  if (!m) return [];
  const P = (spec.params ||= {});
  const out = [];
  const others = (param) => emitters(param).filter((i) => i.spec.id !== spec.id);
  for (const p of m.params || []) {
    const b = P[p.name];
    const mode = !b ? "" : "value" in b ? "value" : "filter" in b ? "filter" : "from" in b ? "from" : "";
    const detail = h("div");
    if (mode === "value") detail.append((p.choices || []).length
      ? h("select", {onchange: (e) => change(() => { b.value = e.target.value; })}, ...p.choices.map((c) => h("option", {value: c, text: c, selected: String(c) === String(b.value)})))
      : h("input", {value: b.value ?? "", placeholder: p.example ?? "", onchange: (e) => change(() => { b.value = e.target.value; })}));
    if (mode === "filter") detail.append(h("select", {onchange: (e) => change(() => { b.filter = e.target.value; })},
      ...(S.layout.filters || []).map((f) => h("option", {value: f.id, text: `${f.label || f.id} (${f.dimension})`, selected: f.id === b.filter}))));
    if (mode === "from") {
      const srcs = others(p.name);
      detail.append(srcs.length ? h("div", {class: "b-checks"}, ...srcs.map((i) => h("label", {},
        h("input", {type: "checkbox", checked: asList(b.from).includes(i.spec.id), onchange: (e) => change(() => {
          const set = new Set(asList(b.from));
          if (e.target.checked) set.add(i.spec.id); else set.delete(i.spec.id);
          b.from = set.size === 1 ? [...set][0] : [...set];
        })}), i.spec.id))) : h("span", {class: "muted small", text: `no item here emits ${p.name}`}));
    }
    out.push(h("div", {class: "b-param"},
      h("div", {}, h("b", {text: p.label || p.name}), h("code", {class: "small", text: p.name + (p.required ? " · needed" : "")})),
      h("select", {onchange: (e) => change(() => {
        const v = e.target.value;
        if (!v) delete P[p.name];
        else if (v === "value") P[p.name] = {value: p.default ?? (p.choices || [])[0] ?? ""};
        else if (v === "filter") P[p.name] = {filter: (S.layout.filters || [])[0]?.id || ""};
        else P[p.name] = {from: others(p.name)[0]?.spec.id || ""};
      })},
        h("option", {value: "", text: "not set", selected: !mode}),
        h("option", {value: "value", text: "a fixed value", selected: mode === "value"}),
        h("option", {value: "filter", text: "a filter's choice", selected: mode === "filter", disabled: !(S.layout.filters || []).length}),
        h("option", {value: "from", text: "what is selected in…", selected: mode === "from", disabled: !others(p.name).length})),
      detail));
  }
  const star = P["*"];
  const any = others(null);
  if (any.length) out.push(h("div", {class: "b-param"},
    h("div", {}, h("b", {text: "Everything selected in…"}), h("code", {class: "small", text: "*"})),
    h("p", {class: "muted small", text: "Takes every parameter those items emit that this widget accepts (a ward, or a drawn area)."}),
    h("div", {class: "b-checks"}, ...any.map((i) => h("label", {}, h("input", {type: "checkbox", checked: !!star && asList(star.from).includes(i.spec.id),
      onchange: (e) => change(() => {
        const set = new Set(star ? asList(star.from) : []);
        if (e.target.checked) set.add(i.spec.id); else set.delete(i.spec.id);
        if (!set.size) delete P["*"]; else P["*"] = {from: set.size === 1 ? [...set][0] : [...set]};
      })}), i.spec.id)))));
  return out;
}

function drawerSettings() {
  const side = S.sel.side, dr = lay()[side];
  if (!dr) { S.sel = null; return dashboardSettings(); }
  const out = [h("h2", {text: `${side === "left" ? "Left" : "Right"} drawer`}),
    h("p", {class: "muted small", text: "A panel at the side; what it shows (its state) follows what is selected. On a phone it becomes a bottom sheet."}),
    h("div", {class: "b-two"},
      h("label", {}, "width (px)", h("input", {type: "number", min: 160, max: 800, value: dr.width || 380, onchange: (e) => change(() => { dr.width = Math.max(160, Math.min(800, +e.target.value || 380)); })})),
      h("label", {}, "mode", h("select", {onchange: (e) => change(() => { dr.mode = e.target.value; })},
        h("option", {value: "overlay", text: "over the canvas", selected: dr.mode !== "push"}), h("option", {value: "push", text: "beside it", selected: dr.mode === "push"}))),
      h("label", {}, "at first", h("select", {onchange: (e) => change(() => { dr.open = e.target.value === "open"; })},
        h("option", {value: "open", text: "open", selected: dr.open !== false}), h("option", {value: "closed", text: "closed", selected: dr.open === false})))),
    h("h3", {text: "States"})];
  const sources = emitters(null);
  for (const [i, st] of dr.states.entries()) {
    const isDefault = !st.when;
    const params = [...new Set(asList(st.when?.from).flatMap((f) => meta(findItem(f)?.spec.widget)?.emits || []))];
    out.push(h("div", {class: "b-state"},
      h("div", {class: "b-grid4", style: "grid-template-columns:1fr 1fr"},
        h("label", {}, "id", h("input", {value: st.id, onchange: (e) => change(() => { const v = e.target.value.trim(); if (S.tab[side] === st.id) S.tab[side] = v; st.id = v; })})),
        h("label", {}, "title (shown at the top)", h("input", {value: st.title || "", onchange: (e) => change(() => { st.title = e.target.value; })}))),
      isDefault ? h("p", {class: "small", text: "The default state: shown when nothing (else) is selected, and by the back button."})
        : h("div", {},
          h("span", {class: "small muted", text: "Shown when something is selected in:"}),
          h("div", {class: "b-checks"}, ...sources.map((s) => h("label", {}, h("input", {type: "checkbox", checked: asList(st.when.from).includes(s.spec.id),
            onchange: (e) => change(() => {
              const set = new Set(asList(st.when.from));
              if (e.target.checked) set.add(s.spec.id); else set.delete(s.spec.id);
              st.when.from = set.size === 1 ? [...set][0] : [...set];
            })}), s.spec.id))),
          h("span", {class: "small muted", text: "…that sets:"}),
          h("div", {class: "b-checks"}, ...params.map((p) => h("label", {}, h("input", {type: "checkbox", checked: asList(st.when.param).includes(p),
            onchange: (e) => change(() => {
              const set = new Set(asList(st.when.param));
              if (e.target.checked) set.add(p); else set.delete(p);
              st.when.param = set.size === 1 ? [...set][0] : [...set];
            })}), p)))),
      S.editor && !isDefault ? h("button", {type: "button", class: "ghost danger", text: "Remove state", onclick: () => change(() => { dr.states.splice(i, 1); })}) : null));
  }
  if (S.editor) out.push(h("div", {class: "b-row"},
    h("button", {type: "button", text: "+ State", disabled: !sources.length ? true : null, onclick: () => change(() => {
      const s = sources[0];
      const taken = new Set(dr.states.map((x) => x.id));
      let id = "selected", n = 2;
      while (taken.has(id)) id = `selected${n++}`;
      dr.states.push({id, title: "", when: {from: s.spec.id, param: (meta(s.spec.widget)?.emits || [])[0]}, items: []});
      S.tab[side] = id;
    })}),
    h("button", {type: "button", class: "danger", text: "Remove drawer", onclick: () => change(() => { delete lay()[side]; S.sel = null; })})));
  return out;
}

function historyPanel() {
  const list = h("ul", {class: "b-history"}, h("li", {class: "muted", text: "Loading…"}));
  call("GET", `/dashboards/${encodeURIComponent(S.name)}/history`).then((r) => {
    fill(list, ...r.versions.map((v) => h("li", {},
      h("b", {text: `v${v.version}`}), " ", h("span", {class: `b-pill ${v.status === "published" ? "ok" : "warn"}`, text: v.status}),
      h("div", {class: "muted small", text: `${v.by} · ${(v.at || "").slice(0, 16)}${v.note ? ` · ${v.note}` : ""}`}),
      S.editor && v.status === "published" && v.version !== S.published?.version
        ? h("button", {type: "button", text: "Publish this again", onclick: async () => {
          const out = await call("POST", `/dashboards/${encodeURIComponent(S.name)}/rollback`, {version: v.version});
          location.reload();
          return out;
        }}) : null)));
  }).catch((e) => fill(list, h("li", {class: "b-err", text: e.message})));
  let armed = false;
  return [h("h2", {text: "History"}), h("p", {class: "muted small", text: "Every version is kept. Publishing an earlier one again makes it the newest."}),
    h("button", {type: "button", class: "ghost", text: "← Back to the dashboard", onclick: () => { S.sel = null; renderInspector(); }}), list,
    S.editor ? h("div", {class: "b-row", style: "margin-top:16px"}, h("button", {type: "button", class: "danger", text: "Archive this dashboard", onclick: async (e) => {
      if (!armed) { armed = true; e.target.textContent = "Click again to archive (embeds stop showing it)"; return; }
      await call("POST", `/dashboards/${encodeURIComponent(S.name)}/archive`);
      location.href = "/dashboards";
    }})) : null];
}

if (body.dataset.page === "dashboards") listPage();
if (body.dataset.page === "dashboard") dashboardPage();
