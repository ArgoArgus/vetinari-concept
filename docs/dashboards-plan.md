# Dashboards: plan

Pre-built dashboards made from the widgets, put together by staff in the gallery by drag and drop, stored as
data, and embedded in an app (M360) with one element. Agreed on 16 December 2026; `OUTSTANDING.md` (section 2)
tracks it.

**Status (16 December 2026):** steps 1 to 4 are done and checked in Chrome: storage and the API,
`<pg-dashboard>` (the demo M360 page runs on it), assignment by rules, and the builder in the gallery, with
two review passes, filters as dropdowns (canvas, drawer or a top bar; options from the server), a publish
modal that shows what changed, and the gallery on Tailwind. What's next is under "Next" below.

## Principles

- **Built, not coded.** The widgets already declare what a builder needs (their parameters, what they emit,
  their kind), so a dashboard is a layout of placed widgets plus how they're wired, made in the gallery. No
  dashboard code in `projects/`.
- **A dashboard is plumbing; the widgets do the work.** Data scoping stays in the widgets: a tenant sees only
  its regions and types in every widget, whichever dashboard it's on. A dashboard adds layout, wiring and
  who may open it, never data access.
- **The host app stays thin.** It asks which dashboards its signed-in customer has, shows them (as tabs, a
  menu, whatever suits it) and puts one `<pg-dashboard>` on the page. Tokens work as for widgets.
- **Two audiences.** A `tenant` dashboard is for customers' pages: tenant-safe widgets only, shown
  through tenant embeds that list it, to the tenants its rules match. An `internal` dashboard is for the
  team's own tools: any widget, shown only through internal (unscoped) embeds that list it and in the
  gallery; never to a tenant, and it takes no rules.
- **Staff build; tenants don't (yet).** Building and publishing is a staff role in the gallery. Tenants
  building or adjusting their own is much later and out of scope here.
- **The runtime before the builder.** The stored format is proven by a real dashboard (Market Explorer)
  running from hand-written JSON before the builder exists; the builder is then an editor for that format.

## The model

A dashboard has a name, a title, and a layout per **device type** (desktop, tablet, phone). Each layout is a
**freeform canvas** and, optionally, a **left and/or right drawer**.

```json
{
  "name": "market-explorer", "title": "Market Explorer",
  "filters": [{"id": "type", "label": "Type", "dimension": "location_type"},
              {"id": "region", "label": "Region", "dimension": "region"},
              {"id": "place", "label": "Location", "options": {"widget": "demo-location-card", "param": "location_id"}}],
  "layouts": {
    "desktop": {
      "canvas": [
        {"id": "map", "widget": "demo-location-map", "x": 0, "y": 0, "w": 48, "h": "fill", "z": 0,
         "attrs": {"fill": true, "map-controls": "bottom-left"},
         "params": {"location_type": {"filter": "type"}, "region": {"filter": "region"}}}
      ],
      "top": {"items": [{"id": "filters", "kind": "filters"}]},
      "right": {"width": 420, "mode": "overlay", "open": true, "states": [
        {"when": null, "items": [{"id": "summary", "widget": "demo-region-summary"}]},
        {"when": {"from": "map", "param": "location_id"},
         "items": [{"id": "card", "widget": "demo-location-card", "params": {"location_id": {"from": "map"}}},
                   {"id": "trend", "widget": "demo-visits-trend", "params": {"location_id": {"from": "map"}}}]},
        {"when": {"from": "map", "param": ["ward_id", "area"]},
         "items": [{"id": "selection", "widget": "demo-area-summary", "params": {"*": {"from": "map"}}}]}
      ]}
    },
    "phone": {"derived_from": "desktop", "right": {"mode": "sheet"}}
  }
}
```

- **Canvas items** sit anywhere and may overlap (a map behind, panels over it): `x`/`w` in columns of a fine
  grid (48 across, so positions scale with the width), `y`/`h` in rows of 8px, or `h: "fill"` for the full
  height; `z` orders them. Snapping keeps it tidy without forcing a rigid grid.
- **Item kinds:** a widget, `filters` (dropdowns for the dashboard's filters, or the ones it lists), and later
  text and dividers.
- **A top bar** (`top: {items}`), fixed above the canvas and the drawers, holds filters items in a row (two
  columns on a phone). Filters can equally sit on the canvas (a box) or in a drawer state (a column).
- **Drawers** (left, right): a width, `overlay` or `push` (both a full-height panel at the edge; over the
  canvas it covers what's under it, beside it the canvas narrows), open or closed at first, and **states**: which
  widgets show, chosen by what's selected (`when`). The first state with `when: null` is the default; a back
  button returns to it. On a phone a drawer becomes a bottom sheet unless the phone layout says otherwise.
- **Parameters** of a placed widget are fixed (`{"value": "7"}`), from a filter (`{"filter": "region"}`), or
  from another item's selection (`{"from": "map"}`, what it emits). `"*"` takes every parameter the source
  emits that the widget accepts.
- **Device types:** desktop is required; tablet and phone are derived from it (stacked canvas, drawers as
  sheets) until someone lays them out by hand. `<pg-dashboard>` picks by its own width; the host can force
  one (`device="phone"`).

## Storage and versions

A `dashboards` schema in the platform database (beside `entitlements`), owned by the widget server:

| Table | What |
| ----- | ---- |
| `dashboards` | name (unique, like a widget name), title, created by/at, archived (never hard-deleted) |
| `versions` | dashboard, version number, the JSON, status (`draft` / `published`), by, at, note |
| `assignments` | dashboard, a rule (below), by, at, note |

- Edits save a draft; **publish** makes a new version after validation; embeds show the latest published
  version. Earlier versions stay, so a publish can be rolled back.
- **Validation** (on publish, and shown in the builder as you go), against the widgets on main: every widget
  exists and is tenant-safe; every parameter binding fits what the widget accepts and what its source emits;
  every filter's dimension is one the grants use; every drawer state's `when` is something an item emits.
- **Broken dashboards:** when a widget is renamed or removed on main, the gallery marks the published
  dashboards that use it, and `<pg-dashboard>` shows a calm placeholder for that item, not an error page.
- A **draft can be previewed against a widget branch**, as single widgets are now.

## Assignment

Staff assign a dashboard, from its page in the gallery, with **rules**. A tenant may open the dashboard
when any of its rules matches; within a rule, every condition must hold:

| Condition | Matches |
| --------- | ------- |
| `tenant` | named tenants (`demo:harbor-foods`) |
| `provider` | every tenant from a provider (e.g. every M360 customer), including ones added later |
| `grant` | tenants granted a value in a dimension: `location_type` has `shop`, `region` has `north`; any dimension the grants use |

For example, "M360 customers with outlet type shop" is one rule, `provider = m360` and `grant
location_type has shop`; "Harbor Foods" is another, `tenant = demo:harbor-foods`.

- A tenant granted **all** of a dimension (`*`) matches any value in it: a customer with every outlet type
  has shops. A rule can say "exactly" to match only tenants granted that value by name.
- Checked when a token is used, from the tenant and its grants (active tenants only, within their dates, as
  now), so a grant a provider adds or removes later changes who sees the dashboard with no reassigning.
  Nothing is copied into `entitlements.grants`, so the providers' rows stay theirs alone (tenants are never
  wiped; each provider touches only its own rows).
- Validation: a `grant` condition's dimension must be one the grants use, and the builder offers the values
  seen in them. The assign screen shows which tenants a rule matches now, before saving.
- A dashboard assignment lets the tenant use the dashboard's widgets **inside that dashboard**, so its widgets
  needn't also be granted one by one. Outside a dashboard, the `widget` grants apply as now.
- The tenants page shows each tenant's dashboards and the rule that gives each one.

## The runtime: `<pg-dashboard>`

In `embed.js`, beside `<pg-widget>` and built from it: every placed widget is a `<pg-widget>`, so tokens,
theming, `fill`, `map-controls`, `follow` and the select events carry over.

```html
<script type="module" src="https://widgets.<domain>/embed.js?key=pgw_..." data-token-url="/api/token"></script>
<pg-dashboard name="market-explorer"></pg-dashboard>
```

- Renders the canvas, the drawers and their states; filters set the bound widgets' parameters; a selection
  switches drawer states and feeds the widgets that take it.
- Gives a widget its name only when it's shown (as the demo page does now), so hidden ones don't fetch.
- Picks the layout by its width; `device` forces one. Host styling (`--pg-*`) applies to every widget.
- Events for the host: `pg-dashboard:select` (the selection), `pg-dashboard:state` (which drawer state).

API (version 1, beside the widget endpoints):

| Endpoint | What |
| -------- | ---- |
| `GET /api/v1/dashboards` | the dashboards this token (tenant) or key may open: name, title, devices |
| `GET /api/v1/dashboards/<name>` | the published layout (what `<pg-dashboard>` loads) |

Embed keys gain a list of dashboards they may show, as they have for widgets.

## The builder (gallery → Dashboards)

- **List:** every dashboard, its status (draft, published, broken), who it's assigned to; new, clone,
  archive.
- **Canvas:** a palette of widgets (searchable by category, kind and tags, as the gallery is) to drag onto
  the canvas; move, resize and layer items on the grid (pointer events, no library). Add a top bar, a left or
  a right drawer, then drag widgets (filters, in the top bar) into them.
- **Device tabs:** desktop, tablet, phone; the derived ones can be detached and laid out by hand.
- **Item settings,** generated from the widget's declared parameters: each one fixed, from a filter, or from
  a selection (only the sources that emit it are offered); host attributes (`map-controls`, header, frame).
- **Drawer states:** "show when …" from what items emit; the default state.
- **Filters:** add one, label it, and say where its options come from (automatic, a widget parameter's
  choices or lookup) and which grant dimension keeps them to a tenant; the builder says what it offers.
- **Preview as a tenant,** live with real tokens, at each device's width; a draft against a widget branch.
- **Publish** (with a note), version history, roll back. **Assign** to tenants and providers.
- Who: staff with the role `dashboard-editors` (Keycloak group); everyone on staff can view and preview.

## What gets renamed or extended

- The gallery: Widgets and Dashboards in the bar; the integration docs gain `<pg-dashboard>`.
- Embed keys: a dashboards list (`add-embed --dashboards`).
- `HOST_ATTRIBUTES` / `RESERVED`: shared by both elements, as `<pg-dashboard>` passes them on.
- The widget server serves dashboards too; its code name (`playground_widgets_server`) is in the deferred
  code-name rename (`OUTSTANDING.md` section 5), where a neutral name fits it.
- Widget metadata matters more: the builder shows widgets missing parameter labels or `emits`.

## Steps

1. **Storage and the API (done):** the `dashboards` schema, versions, validation against main, `GET` endpoints;
   Market Explorer and Movement written by hand as JSON and published by a `playgroundctl` command (for the
   demo, from `demo/`). Unit tests for validation.
   Done: schema `dashboards` (sandbox bootstrap), `dashboards.py` in the widget server (format, checks,
   rules), `/api/v1/dashboards[/<name>]` and `/gallery-api/v1/dashboards[/<name>|/check]`, embed keys'
   dashboards (`add-embed --dashboard`), `playgroundctl dashboards / dashboard-publish / dashboard-assign /
   dashboard-unassign / dashboard-archive`, and the demo's `demo/dashboards/` (Market Explorer for every demo
   tenant, Movement for those granted kiosks, Demo operations internal), published by `demo-publish`.
2. **`<pg-dashboard>`:** the canvas, drawers and states, filters, bindings, device types. The demo page is
   rebuilt on it: M360's bar, tabs from `/api/v1/dashboards`, one `<pg-dashboard>`; most of `app.js` goes.
   Done: `<pg-dashboard>` in `embed.js` (canvas, drawers with states and back, filters (now dropdowns) from the
   tenant's grants, bindings incl. several sources, desktop/tablet/phone with derived layouts stacking the
   canvas and turning drawers into bottom sheets, `list()`, events), filter choices from the server
   (`filters` in the dashboard's answer), the integration docs, and the demo page rebuilt on it.
3. **Assignment (done):** `assignments` and their rules (tenant, provider, grant value), the token-time check,
   widgets allowed inside an assigned dashboard, the tenants page. The demo tenants get different
   dashboards by rule (e.g. Movement for tenants with the kiosk type).
   Done: rules and the token-time check came with step 1. An embed that lists a dashboard may show its
   widgets, and a tenant a dashboard's rules match may use them on top of its widget grants (the scope's
   fingerprint names those dashboards, so cached renders follow rule changes). Not "only inside the
   dashboard": the server can't tell where a request comes from, and a tenant that sees a widget in its
   dashboard sees that data anyway. `/api/v1/me` lists the tenant's dashboards; the gallery's tenants
   page shows each tenant's dashboards and the rule that gives each.
4. **The builder (done, first version):** the list, the canvas and palette, drawers and states, settings and bindings, filters,
   device tabs, preview as a tenant, publish and history, assign. The hand-written demo dashboards are then
   edited in it.
   Done: `/dashboards` (list, new, copy) and `/d/<name>` (palette, canvas with drag/move/resize on the grid,
   drawers with states, an inspector for the dashboard, items, bindings, drawers and rules, device tabs with
   "lay out by hand", autosaved drafts with stale-draft protection, publish refused with errors, history and
   publish again, archive, a live preview as a tenant). Writes go through the widget server's own login
   `dashboards_writer` (these tables only, no DELETE); editors are the Keycloak groups `dashboard-editors` and
   `playground-admins` (`playgroundctl dashboard-editor USER`). The demo's chart hook now only adds demo
   dashboards that don't exist: once there, the builder owns them.
5. **Later:** more item kinds (text, dividers), per-tenant default filters, saved views per user, tenants
   adjusting their own dashboards.

**Next** (from the reviews; in `OUTSTANDING.md` too):
- The builder: an undo toast; a helper that wires a widget's required parameters (offer the filters and
  selections that can feed them; the wiring warnings below already name them).
- The demo: decide which Market Explorer and Movement are the demo's (the builder's published v7 and v3,
  or `demo/dashboards/*.json`) and bring the repo files in line; highlight the selected ward or location on
  the map.
- Housekeeping: archive the test dashboard `review-copy`.

Each step is checked live as the demo has been (the demo page, tenant scoping, screenshots in both themes)
and ends with `task test`, `task validate`, `task check`.

## Builder review (16 December 2026, in Chrome)

Reviewed in a browser on a copy of Market Explorer, at 1568×705. The base holds up (drafts, publishing,
history, preview as a tenant, drawers and their states). What made it hard to use:

| # | Finding | Fix |
| - | ------- | --- |
| 1 | One click on a palette item adds it; no undo; Delete does nothing. A draft gathered five maps. | Adding is a drag or an explicit +; undo/redo (Ctrl+Z, Ctrl+Shift+Z); Delete removes the selection; Escape deselects; arrow keys nudge (Shift: 4). |
| 2 | Items stacked exactly on top of each other: nothing on the canvas says so; Layers' "front first" order is wrong for items on the same layer. | Layers in true drawing order, with remove; a warning when two canvas items cover each other exactly. |
| 3 | Dragging from the palette relies on HTML5 drag-and-drop: fiddly, no clear drop target, untestable. | Pointer-based drag with a ghost and a highlighted target (canvas or a drawer state), as boxes are moved. |
| 4 | Canvas and preview fit the window's width only: the stage scrolls both ways. | Fit both width and height. |
| 5 | Preview keeps the editing columns and starts as staff (every row). | Preview takes the full width; it starts as the first tenant the dashboard's rules match. |
| 6 | An empty drawer (a "push" left drawer with nothing in it) takes 300px in the dashboard itself. | `<pg-dashboard>` leaves out a drawer whose state is empty. |
| 7 | "A copy of" took the latest draft, not what is published. | Copies take the published version (the latest draft if never published). |
| 8 | Layers: cramped (own scrollbars, clipped ids). | Restyled (see Styling below). |

Done the same day (checked in Chrome): 1–7, and what the review turned up on the way:
- The gallery's asset URLs carry a stamp of the static files (`?v=`): a browser had kept an old `builder.css`
  beside a new `builder.js` (the stylesheet's 60-second cache), leaving the editor half updated.
- A widget still missing a required parameter (a card before a location is picked) waits, hidden, instead of
  showing an error with a traceback (the dashboard answer carries each widget's `needs`); a drawer whose state
  shows nothing is left out.
- A device that follows the desktop layout (tablet, phone) shows the live result under its note, not an empty
  stage, so "Lay it out by hand" is a choice made having seen it.
- Duplicate (Ctrl+D); the item's keys are listed under its settings.

A second pass (in Chrome, after the move to Tailwind) on the layout:
- Drawers are edited in panels beside the frame, or in a row below it when that leaves the canvas bigger; on
  the frame a dashed outline shows where each sits, and a drawer "beside the canvas" narrows the canvas as in
  the page. They no longer cover the canvas (and "Hide drawers" went).
- The left column has two tabs, Add and Layers, each a single scroll the column's height.
- The inspector's parts fold (Basics, Filters, Who sees it; Place, Look, Parameters; Size and place, States),
  remembered while the page is open; section titles carry counts ("Parameters · 1 needed").
- Problems say where they are in words ("card in the right drawer's state location") and select the item when
  clicked; with an item selected its own come first, the rest folded.
- A full-height box labels itself at the bottom (panels sit over its top); a box says how many items are
  exactly under it.
- The palette and the inspector fold to a rail (their buttons, or `[` and `]`), remembered in the browser: the
  canvas and the drawer panels take the width (at 1568×705, about 80% of real size against half).

Publishing is a modal (the toolbar's "Publish…", or its "N unpublished changes"): what the draft changes since
the published version, in words ("Right drawer now over the canvas", "Card added to the top bar"), the errors
(they stop it) and warnings (each a link to its item), and a note for the history. The toolbar says whether
there are unpublished changes. (It was a popover in the toolbar, which scrolls sideways and cut it off.)

The work area fits the window: its grid row was sized by its content, and the stage sizes the canvas from its
own height, so the two grew together and the stage, palette and inspector ran past the window's bottom edge
(a scrollbar on the stage, the inspector's end out of reach). Checked in edit and preview on every device,
folded and not.

## Widgets in dashboards (16 December 2026)

Dashboards wire widgets by parameter **names** (a click emits `{name: value}`, the widgets that take the name
follow it, a filter sets the parameters bound to it), so a widget works in them only if its names do. What
made the demo's widgets awkward in Market Explorer wasn't a broken name (their names connect) but filters that
reached some widgets and not others: the summary, the selection summary and the movement heatmap took no
`region` or `location_type`, so the dashboard's filters left them showing everything.

- **Rules for widget authors** (the build-widget skill's `reference.md` and `SKILL.md`, the authoring docs'
  "Widgets in dashboards", a comment in the widget template): one name, one meaning (name, type, scope kind);
  pickers emit, details take one id with a lookup, summaries take the filters of what they summarise; filters
  optional and shared; only ids required; readable at a drawer's 380 px; `Empty` says what to do.
- **Connection checks across a revision's widgets** (`playground_helpers.widgets._connect`, run by
  `discover()`, so the gallery's "To tidy" and `check()` show them as warnings; `run()` ignores warnings): an
  emitted name no widget takes (with the likely intended one), an id nothing emits and without a lookup, a
  name with different types or scope kinds, a picker that emits nothing, a detail without an id.
- **Wiring checks in a dashboard** (`dashboards._wiring` and the filter checks, warnings in the builder and the
  publish modal): a widget that takes what another item emits but doesn't follow it, one that takes what a
  filter sets on the others but isn't bound to it, a drawer state that opens on a selection none of its widgets
  uses, a filter bound to nothing, a filter bound to parameters with different choices (its dropdown mixes
  them). The live Market Explorer draft v8 showed the last two at once (the map's region bound to Type).
- **The demo's widgets:** the summary, the selection summary and the heatmap take the same optional
  `location_type` and `region` as the map (shared `type_param()`, `region_param()`), narrowed within the
  tenant's scope; `demo/dashboards/demo-market-explorer.json` binds them to the filters.
- **The builder:** a shortcuts panel (`?`, or the toolbar's `?`; Shift+/ too, as some keyboards and tools send
  it); snap guides: a box being moved or resized snaps its edges and centre to the other items' and the
  canvas's within about 16 px (at least a grid step), dashed orange lines show the alignment, Alt turns it
  off. Checked in Chrome (the snap by scripted drags: the centre landed on the canvas's centre from 0.8 of a
  column off; with Alt it stayed off).

## Filters: dropdowns, placed anywhere, options from the server

Filters stay part of the dashboard, not a widget: a filter is shared state that several widgets bind to
(`{"filter": "region"}`), so it lives in the dashboard's definition; items only show it. What it offers is
worked out on the server (`dashboards.options_source`, `filter_values`), most specific first:

1. `options: {widget, param}`: that widget parameter's `choices`, or its `lookup` (the "widget-like" source:
   a Python function in the widget's code that runs on the server).
2. Otherwise inferred: the choices of the parameters bound to it; else the lookup of a bound one.
3. Otherwise its `dimension`: the tenant's granted values (staff see every value granted to anyone).

A dimension also keeps choices to the tenant's grants; a lookup keeps to the tenant itself (the param's
`scope`, or `tenant_lookup`). Lookups are fetched by the page (the widget's lookup endpoint, 100 at a time),
with a search field when there are more. Inference covers most cases with nothing to set; the explicit
`options` covers a filter whose bound parameters are free text, or a list that should come from elsewhere.

- Dropdowns ("All" first) replace the chips; every dropdown of a filter agrees.
- The builder: a "+ Top bar" region on the frame (drop Filters onto it), a filters item's "Shows" ticks,
  and per filter its options source and dimension, with what it offers in words ("the server:
  demo-location-card · location_id's lookup (each tenant's own)").
- Checked in Chrome (review-copy, as Harbor Foods): Type and Region kept to its grants, Location from the
  card's lookup (its own locations; search asks the server), the map following Region, a card bound to
  Location; a Filters item in the left drawer; the phone's top bar in two columns; light and dark.

## Category Pulse: how far the widgets and dashboards go (16 December 2026)

A dashboard made to stretch them (`demo/dashboards/demo-category-pulse.json`, the widgets in
`demo/projects/widgets/demo_products.py`, over the seed's new product tables): 11 widgets on the canvas, three
drawer states, six filters, and every click narrowing the page. What it needed, now in the platform:

- Blocks: `Chart` kinds treemap, sunburst, sankey, graph (force-laid, draggable), heatmap, radar, gauge and
  funnel; `colors` (one category, one colour, in every chart), `labels` (people read names, clicks select ids),
  bubble scatters (`size`, `label`) and emitting any column of a chart's data. `Kpi` deltas (good up or down)
  and sparklines; `List` ranked bars, colours and good/bad badges; `Map` bubbles (`size`), shading (`shade`),
  fixed colours and a legend. The `compact` number formats (R 1.2M).
- Dependent filters: a lookup may take the widget's other parameters (`pick_subcategory(q, limit,
  category=None)`); `filter_values` says which filter feeds each (`depends`), and the page asks again when
  that filter changes, letting go of a value that no longer fits. The lookup endpoint takes them as `p.<name>`.
- Filters that follow a selection (`follow: {from, param}`): a click on the treemap, the trend, the sankey,
  the heatmap, the network or the movers sets Category, Subcategory, Region or Type, so the whole page narrows
  (cross-filtering); All clears it. Checked: an item that doesn't emit the parameter is a warning.

Checked in Chrome against the live demo data (a local stand-in for the API that rendered the worktree's
widgets): every widget ready; a treemap click set Category and Subcategory and narrowed Subcategory's list; a
new Category let go of a Subcategory outside it; a sankey region set Region; a location picked in the table
opened its range in the drawer; the map's gaps mode, the network's "bought with" list and the insights
followed the line. Not yet looked at with eyes on the screen (screenshots failed that session): the look in
light and dark, and the phone's stacked layout.

Limits it found (next):
- Choices show their raw values (Months "3", Map shows "gaps"): a `Param` choice needs a label.
- The builder doesn't edit `follow` yet (the JSON does); its filter settings could offer "set by a click in".
- A dashboard can't say a filter's default (Months starts at "All", which the widgets read as their own 12).
- A heatmap can emit only its x, y and value; the scatter's way (any column of the data) would suit it too.
- `period` comparisons are each widget's own (year on year here); a shared "compare with" filter would help.

## Styling: Tailwind v4 with the frontend's theme

Every Vetinari page is on Tailwind v4 with M360's theme (done 16 December 2026, page by page, checked in
Chrome in both themes): the gallery and the builder, the integration page, the home page and the demo M360
page. The hand-written stylesheets (`brand/vetinari.css`, `gallery.css`, `builder.css`, `m360.css`) are gone.
Not the widgets: `embed.js` draws inside a shadow root in other people's pages, themed by `--pg-*` custom
properties; Tailwind there would ship a stylesheet into every host.

- **The theme:** `styles/theme.css` (in the widget server) is ../frontend's `@theme` and `dark` variant
  (`.dark` on `<html>`), copied by `task theme:sync` (`deploy/theme-sync.sh`); `task validate` warns when
  they differ. `brand/vetinari.js` sets `.dark` or `.light` (dark unless the viewer chose light) on every page;
  `brand/` keeps it, Manrope, the logos and the favicon.
- **The gallery** (`styles/app.css` → `static/build/app.css`): its templates, `gallery.js`, `builder.js`, the
  shared `static/ui.js` (class strings `C`, `pill()`, the DOM helper `h()`) and `static/integration.html`.
  `@layer base` has the page basics (colours, type, links, inline code, code blocks, `--vt-bar`); component
  classes only where utilities don't say it well: the docs' prose (`.doc`), the canvas grid, the resize corner,
  a drop target, the preview's checkerboard and host styles, the cards' fade. Elements the code looks up
  carry `js-*` classes. Built in the image and by Tilt's live update (its triggers: styles, templates,
  `ui.js`, `gallery.js`, `builder.js`, `integration.html`). An import map in `base.html` gives `/static/ui.js`
  the build's `?v=` stamp, as static files aren't versioned.
- **The home and demo pages** (vetinari-workspace `files/home`, vetinari-demo `files/site`): static files in
  ConfigMaps, so their stylesheets (`home.css`, `site.css`) are built by `task css` (`deploy/page-css.sh`)
  from an entry in each chart's `styles/` that imports the gallery's theme, and committed; `task validate`
  fails when one isn't what its entry builds. The home page's repeated markup (cards, icons, panels) is
  component classes with `@apply` in its entry.
- **The CLI:** Tailwind's standalone binary 4.3.0 (../frontend's version; no Node), pinned and SHA-256
  checked by `platform/widgets-server/vendor.py`: in `/opt/tools` in the image, in `.build/tools` for
  `task css`.
- **Pitfalls met:** two width utilities on one element don't combine (the generated CSS's order decides, not
  the class order), so `C.field` is `C.input` without its width; without the brand kit's default margins a
  paragraph's spacing is its own utility (or `.doc`); editing the Tiltfile or `vendor.py` makes Tilt rebuild
  the widget server's images and `helm upgrade` its chart (about 50 s, a new pod).
- **How it got there:** the builder first, with the older CSS kept in a `legacy` cascade layer (and a `tw`
  class clearing its control styles) so pages not yet moved kept their look; then the rest of the gallery
  (`gallery.css` out, `ui.js` shared); then the home and demo pages; then the top bar and base type, when the
  legacy layer and `vetinari.css` went.
