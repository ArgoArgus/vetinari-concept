# Dashboards: plan

Pre-built dashboards made from the widgets, put together by staff in the gallery by drag and drop, stored as
data, and embedded in an app (M360) with one element. Agreed on 16 December 2026; `OUTSTANDING.md` (section 2)
tracks it.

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
              {"id": "region", "label": "Region", "dimension": "region"}],
  "layouts": {
    "desktop": {
      "canvas": [
        {"id": "map", "widget": "demo-location-map", "x": 0, "y": 0, "w": 48, "h": "fill", "z": 0,
         "attrs": {"fill": true, "map-controls": "bottom-left"},
         "params": {"location_type": {"filter": "type"}, "region": {"filter": "region"}}},
        {"id": "filters", "kind": "filters", "x": 1, "y": 2, "w": 8, "h": "auto", "z": 1}
      ],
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
  the canvas; move, resize and layer items freely with snapping (interact.js: plain JavaScript, MIT, as the
  gallery is). Add a left or right drawer, then drag widgets into its states.
- **Device tabs:** desktop, tablet, phone; the derived ones can be detached and laid out by hand.
- **Item settings,** generated from the widget's declared parameters: each one fixed, from a filter, or from
  a selection (only the sources that emit it are offered); host attributes (`map-controls`, header, frame).
- **Drawer states:** "show when …" from what items emit; the default state.
- **Filters:** add one, pick a grant dimension, label it.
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

## Styling: Tailwind v4 with the frontend's theme

The gallery, builder, home page and demo page carry hand-written CSS (`brand/vetinari.css`, `gallery.css`,
`builder.css`, `m360.css`) that copies ../frontend's tokens. ../frontend is Tailwind v4 (`@theme` in
`resources/css/app.css`, `@custom-variant dark` on `.dark`) with Alpine.js. Proposal:

- One shared theme file with the frontend's `@theme` tokens (cprimary/csecondary scales, surface/on-surface/
  outline and their dark variants, Manrope) and the same `dark` variant, so Vetinari and M360 can't drift.
- Tailwind's standalone CLI (one binary, no Node) builds the CSS in the widget server's image, pinned like the
  other vendored assets; Tilt's live update reruns it when templates or scripts change.
- Pages use utility classes in their markup (and in the builder's `h()` calls); component classes only where a
  pattern repeats (a chip, a panel), with `@apply` in the theme file.
- Not the widgets themselves: `embed.js` renders inside a shadow root in other people's pages and is themed by
  `--pg-*` custom properties; Tailwind there would ship a stylesheet into every host. It stays as it is.
- Order: the builder and the dashboards list first (where the styling work is now), then the rest of the
  gallery, then the home and demo pages (served elsewhere: they'd use the built CSS from the widget server, as
  they use the brand kit now).

Started 16 December: the builder and the dashboards list are on Tailwind.
- `styles/theme.css` is ../frontend's `@theme` and dark variant, copied by `task theme:sync`
  (`deploy/theme-sync.sh`); `task validate` warns when they differ.
- `styles/app.css` is the entry: layer order `theme, base, legacy, components, utilities`. The older CSS
  (`brand/vetinari.css`, `gallery.css`) comes in as `legacy`, between Tailwind's reset and its utilities, so
  pages not yet moved keep their look and utilities win on the ones that have. Tailwind-built sections carry
  the class `tw`, which clears the older control styles (borders and padding on every button and field) there.
- The standalone CLI (4.3.0, ../frontend's version; SHA-256 checked by `vendor.py`, in `/opt/tools`) builds
  `static/build/app.css` in the image; Tilt's live update reruns it when templates, `builder.js` or the styles
  change. Pages on it load only that file (`{% block styles %}`).
- `builder.js` uses utilities directly; the controls that repeat share class strings (`C`, `pill()`), and
  elements the code looks up carry `js-*` classes; only the canvas grid, the resize corner and the drop target
  are component classes.
- The rest of the gallery followed the same day: the widget list (filters, categories, cards), a widget's page
  (parameters, look, preview, snippets), tenants and the authoring docs. `gallery.css` is gone; every gallery
  page loads only `static/build/app.css`, and `<main>` carries `tw`. The class strings and the DOM helper live
  in `static/ui.js`, shared by `gallery.js` and `builder.js` (an import map in `base.html` points
  `/static/ui.js` at its versioned URL, as static files aren't). Component classes only for what utilities
  don't say well: the docs' prose (`.doc`: lists, tables, code blocks), the preview's checkerboard, the
  preview's host styles (`--pg-*` sets), the cards' fade. Checked in Chrome, light and dark.
- The home page (vetinari-workspace, `files/home`) and the demo M360 page (vetinari-demo, `files/site`) followed:
  static files in ConfigMaps, so their stylesheets are built by `task css` (`deploy/page-css.sh`, the same pinned
  CLI fetched into `.build/tools`) from entries in each chart's `styles/` that import the gallery's theme, and
  committed (`home.css`, `site.css`); `task validate` fails when one isn't what its entry builds. The home page
  no longer loads `vetinari.css` (only `vetinari.js`, the theme switch); `m360.css` is gone. Their repeated
  markup (the home page's cards, icons, panels) is component classes with `@apply` in the entry.
- Then the gallery's top bar, its base type and the integration page: the top bar is utilities (`base.html`; the
  integration page has a copy), the page basics (colours, type, links, inline code, code blocks, `--vt-bar`)
  are `app.css`'s `@layer base`, the prose headings and paragraphs are `.doc`, and the integration page loads
  the gallery's build (`app.css` scans it). `brand/vetinari.css` and the legacy layer are gone; `brand/` keeps
  the font, the logos, the favicon and `vetinari.js` (the theme switch every page uses). Every Vetinari page is
  now on Tailwind with M360's theme.
- The CSS live update's triggers list `static/ui.js` and `static/gallery.js` (not `gallery.css`). Editing the
  Tiltfile made Tilt rebuild the widgets images and `helm upgrade` the chart (50s, a new pod, no uninstall).
