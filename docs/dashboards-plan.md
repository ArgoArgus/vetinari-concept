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
- **Item kinds:** a widget, `filters` (chips from the tenant's grants for the filters defined), and later text
  and dividers.
- **Drawers** (left, right): a width, `overlay` or `push`, open or closed at first, and **states**: which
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
   Done: `<pg-dashboard>` in `embed.js` (canvas, drawers with states and back, filters with chips from the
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
