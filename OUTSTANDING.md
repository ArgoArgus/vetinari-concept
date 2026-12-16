# Outstanding

What is still open, as of 16 December 2026. Take items off as they are
done; `README.md` and `DEMO.md` describe what exists.

## 1. The first install (to do together)

The playground came up locally on k3d on 15 December 2026, from a new
cluster, with every chart installing first time, and `task check` passes
(149 checks, about 3 minutes). That covers the sandbox bootstrap and the
`entitlements` contract, Dagster's `__ASSET_JOB` (the workflow materialises
through it), the browser check's fake origin, the embed keys m11 reads,
External Secrets, Gitea Actions with rootless BuildKit, the CoreDNS override
and the wildcard Ingress.

- [ ] OpenBao keeps its data across restarts (static seal, pebbledb): try
      `task stop` / `task start`, then `task check`.
- [ ] A node address that survives restarts: nothing fixes it today (Docker
      assigns one), and etcd breaks if it changes (README, "If the cluster
      won't start"). Try a k3d-managed subnet in `deploy/local/cluster.yaml`
      (`subnet: auto`), which should give the node a fixed address; needs a
      new cluster, then a stop/start round trip (with the OpenBao item above).
- [ ] Run what `task check` doesn't: milestones m5, m6, m8 and m9 on their
      own, m10's full set (`python -m check.m10`), and `task skill-eval`.
- [ ] Deploy to the shared dev cluster with Helmsman (`task dev:…`; settings
      in `.envrc.local` only).

## 2. Content on the clean base

- [ ] The optional demo set, planned in `docs/demo-plan.md`: fake data in
      Centurion (its own PostGIS database and bucket, registered as a source
      and a store), a movement-to-measurement pipeline, seven widgets, two
      demo tenants, and Martin. In order:
  - Done: the chart and `demo-setup` (step 1), the seed and pictures (step 2), the pipeline,
    materialised by Dagster's automation sensor (step 3), the widgets and the scope kind
    `demo_location` (step 4), the two demo tenants (asset `demo_tenants`) and the embeds
    `demo-internal` / `demo-tenants` (step 5), and Martin: a private tile server
    (`add-tiles --upstream`) with the locations and a movement heatmap, scoped per tenant.
  - Done: made-up wards (seed v3, Voronoi cells; Martin `demo_wards`, scope kind `demo_ward`),
    area drawing on the map, and the selection widget `demo-area-summary` (a ward or a drawn area).
  - Done: the M360 demo page at `demo.<domain>` (chart `vetinari-demo`, `files/site`): dashboard
    tabs (Market Explorer, Movement) drawn by `<pg-dashboard>` from their published layouts (filters,
    the selection's widgets in a drawer), "Viewing as" standing in for M360's sign-in; on Tailwind with
    M360's theme since 16 Dec.
  - Live state (16 Dec): Market Explorer published v7 with a draft v8, Movement published v3 with a draft
    v4, both edited in the builder (the demo hook leaves existing dashboards alone). v7 has the map at half
    width and the right drawer closed at first; `demo/dashboards/*.json` (a fresh install) has the earlier
    layouts with the filters in a top bar. Decide which is the demo's, and copy it into the repo files
    (or publish the files over the builder's versions from a checkout).
  - [ ] The demo page, next: highlight the selected ward or location on the map; the movement
        heatmap is washed out in dark mode.
  - [ ] Step 6, on hold until the demo is complete (not now): `task demo:remove` and
        testing the teardown, a `demo` layer in `task check` (take in the live checks used so
        far: tenant scoping, Martin and ward tile scoping, the dark-mode popup), DEMO.md and README.

  The old demo material isn't at the tag `demo-set-source` in this clone
  (it was local only); `9362c60^` has most of it.
- [x] Dashboards, steps 1 to 4 of `docs/dashboards-plan.md` (16 Dec): storage and the API, `<pg-dashboard>`
      (the demo page on it), assignment by rules (tenants, providers, granted values; internal dashboards),
      and the builder in the gallery.
- [x] Widgets that work in dashboards (16 Dec, `docs/dashboards-plan.md`, "Widgets in dashboards"): the
      builder's shortcuts panel (`?`) and snap guides; connection checks across a revision's widgets (an
      emitted name nobody takes, an id nothing can feed, one name with two meanings, a picker that emits
      nothing: gallery "To tidy" and `check()`); wiring checks in the builder (a widget that could follow a
      selection or a filter but doesn't, a drawer state that ignores its selection); the rules in the
      build-widget skill, the authoring docs and the widget template; the demo's summaries and heatmap take
      the Type and Region filters.
    Live since 16 Dec (widget server rebuilt, revision 27; `demo_locations.py` published to main with
    `publish-projects --update`, 20cf55db). Main's 7 widgets connect cleanly.
  - [ ] Market Explorer's draft v8 (the builder's, by hand): the builder warns that the map's `region` is
        bound to the Type filter (so Type offers types and regions, and Region is bound to nothing), the
        filter "Filter" is bound to nothing, and the summary takes Type and Region but isn't bound to them.
- [x] Product categories for the demo locations, and Category Pulse (16 Dec, `docs/dashboards-plan.md`,
      "Category Pulse"): the seed's product tables (7 categories, 30 lines, 24 months of sales, stock-outs,
      prices, affinities), 12 widgets in `demo_products.py`, and the platform pieces they needed: new chart
      kinds (treemap, sunburst, sankey, graph, heatmap, radar, gauge, funnel), KPI deltas and sparklines,
      ranked bars, map bubbles and shading, dependent filters (a lookup that takes other parameters) and
      filters that follow a click (cross-filtering).
  - [ ] Look at it on screen in light and dark, and on a phone (checked by script so far).
  - [ ] Its limits (the plan): labels for choices, `follow` in the builder, filter defaults, heatmap emits.
- [ ] Dashboards, what's next (`docs/dashboards-plan.md`, "Next"): an undo toast in the builder, a helper
      that wires a widget's required parameters, more item kinds (text, dividers), per-tenant default filters,
      saved views, tenants adjusting their own dashboards. Housekeeping: archive the test dashboard
      `review-copy`.
- [x] The dashboard builder's usability (`docs/dashboards-plan.md`, "Builder review"): undo/redo and keyboard
      (Delete, Escape, arrows), adding by drag or an explicit + (not a click), pointer-based dragging from the
      palette, Layers in true order with remove and a warning for items covering each other, fit to the
      window, preview at full width as a tenant, empty drawers left out, copies from the published version.
      Done 16 Dec, with versioned asset URLs, held-back widgets and live previews for derived devices.
- [x] Dashboard filters (`docs/dashboards-plan.md`, "Filters"): dropdowns; on the canvas, in a drawer or in a
      top bar; options from the bound parameters' choices, a widget parameter's server-side lookup (inferred
      or chosen), or a grant dimension. Done 16 Dec; Market Explorer's are in a left drawer (the builder's
      draft v7, as left by hand), its repo file has them in a top bar.
- [x] The builder after the filters (16 Dec): drawers over the canvas look like those beside it (full height
      at the edge) and both slide open and closed; publishing is a modal with the changes since the published
      version, the errors (they stop it) and warnings, and the toolbar counts unpublished changes; the work
      area fits the window (its grid row grew with the stage, so every column ran past the bottom edge).
- [ ] The widget server's front end in TypeScript, in modules (`docs/web-plan.md`): step 1 (toolchain:
      esbuild vendored in the image, tsc on workstations via devbox's Node, Tilt bundles in the pod; the files
      moved to `web/src/*.ts` unchanged) done 16 Dec. Next: embed.ts into typed modules, then builder.ts,
      then strict types and unit tests.
- [x] Styling on Tailwind v4 with ../frontend's `@theme` (`docs/dashboards-plan.md`, "Styling"): the
      every Vetinari page; not `embed.js` (shadow DOM, `--pg-*`). Done 16 Dec: the builder and the
      gallery (`styles/app.css`, shared `web/src/ui.ts`), the integration page, and the home and demo pages
      (their stylesheets built by `task css` and committed, checked by `task validate`). `gallery.css`,
      `m360.css` and `brand/vetinari.css` are gone.
- [ ] Examples to build on real data: a dlt load, GeoParquet in `curated` with
      an app map on it, `llm_embed` with pgvector in a pipeline, a per-source
      run limit in Dagster, and an end-to-end check of a MySQL source
      (`add-source --kind mysql` is unit-tested only).

## 3. Tenancy

- [ ] A version row in the `entitlements` contract, and a test that the
      bootstrap, the widget server and `playgroundctl` agree on it.
- [ ] Production hardening (see DEMO.md, "Tenants and entitlements"): tenant
      renders in an isolated runner with a login per tenant, and source logins
      scoped to what tenants may see.

## 4. Open from the friction review

Developers and widget authors:
- [ ] A contract for widget names and parameters: explicit `name=`, aliases
      and deprecations, a pull-request check against `main`, a versioned
      `embed/v1.js`.
- [ ] Gallery snippets built from the key and every parameter (tenant keys
      need a token URL).
- [ ] Previews of unmerged widgets in embeds (`ref` for dev-origin keys), or
      document the limit.
- [ ] A public read-only widget catalogue with a schema per widget, and
      documented event payloads.
- [ ] Chrome's Local Network Access: a page on a public origin that embeds
      widgets from a private address (the dev cluster's
      `widgets.vetinari.home.arpa`) makes Chrome ask the viewer first. The
      browser check turns the check off (`m10.py`); document it for
      developers, or serve widgets from a public address.

Data engineers:
- [ ] Deploy feedback on the pull request (a required Dagster definitions
      check, commit statuses after the merge, the deployed commit in Dagster,
      a "what's running" summary); Gitea Actions is the groundwork.
- [ ] One package list for the notebook and pipeline images (or a check that
      compares them).
- [ ] New assets materialised after a merge (an automation condition in the
      template, or CI launching them).
- [ ] A clear message when the 12-hour OpenBao token expires (git asks for a
      username today).
- [ ] The notebook start hook updating `~/projects` on its own
      (`update_projects()` does it on request).
- [ ] A read-only view of the app server's log for app authors.
- [ ] The skills confirm intent with the requester before building, and
      every pull request states what was asked, the choices made and how to
      check it.
- [ ] Gitea tokens with `write:issue`, so people, agents and a check bot can
      comment on pull requests (`ensure_token` in `playgroundctl`).
- [ ] Uploads over 15 MB through JupyterLab's bucket panels are cut to the
      last 1 MB (jupyter-fs ignores chunks): block or warn, and report it
      upstream. The files page handles large uploads.

Maintainers:
- [ ] Guidance repeated across README, DEMO, the projects guide, skills,
      marimo's guide and the docs: one source, or a test that every name in
      doc snippets exists.
- [ ] A static check that `platform/versions.yaml` matches requirements,
      Dockerfiles and chart flags.
- [ ] An upgrade checklist for marimo (`patch-marimo.sh`).
- [ ] The model name in one setting (it is written in many places).
- [ ] Each widget block declares its type and hooks, with a test that every
      block has a renderer in `embed.js`.
- [ ] Tests for the registry and for `embed.js` itself.
- [x] Tilt built `vetinari-ops` once per chart behind one shared image map, so a chart could deploy an
      older copy (the demo's hooks once ran 18-hour-old code and dropped the demo embeds' dashboards).
      Now `deploy/ops-image.sh` tags it by a hash of its files, the resource `ops-image` builds it once,
      and every chart gets that exact reference (`OPS_IMAGE` in the Tiltfile). It is built as the Tiltfile
      loads (a separate resource let charts upgrade before it existed). Tilt still skips a chart's deploy
      when its update is a live update (the widget server's code), so `ops-image-check` turns red, naming
      the chart, until it is triggered.
- [ ] Dagster's pipelines code server can die inside a healthy-looking pod ("No heartbeat received in 30
      seconds, shutting down", 15 Dec 18:06): the proxy stays up, Dagster sees no code (the demo's sensor
      went missing) until the pod is restarted. A liveness probe on the code server (gRPC ping) would
      restart it.
- [ ] Editing the Tiltfile, or a file of the widget server's image other than its code (`vendor.py`,
      the Dockerfile), makes Tilt rebuild the widget server's images and `helm upgrade` its chart (about 50 s,
      a new pod; seen three times on 16 Dec). Harmless (no uninstall), but worth knowing before such an
      edit; a note in the Tiltfile, or a README line.
- [ ] Tilt doesn't rebuild the widget server for SDK edits: its image is `FROM
      playground-notebook`, and its live update syncs only the server's own code,
      so a change to `sdk/helpers` reaches the widget server only after
      `tilt trigger widgets` (now a plain upgrade).
- [ ] The workflow check runs the new app before its asset is materialised,
      so the app stops at "doesn't exist yet" and "runs without errors"
      doesn't show it reading `curated`: run the app again after the
      materialisation.
- [ ] A drift line for `projects/` against Gitea in `task check`.
- [ ] A `MAINTAINERS.md`: the two-repository model, the change checklists,
      how to test, live mount versus image.
- [ ] `playgroundctl add-embed --key` and the onboarding password are marked
      DEMO-ONLY: remove them for production.

## 5. Decisions on hold

- [ ] The rename to Vetinari. Done, what people see: the brand (M360's Tailwind theme from
      ../frontend; `/static/brand` on the widget server keeps Manrope, the Intrade arrow and the
      theme switch), the home page, the widget gallery and integration docs, and the tool titles (Keycloak, Gitea, files,
      CloudBeaver). Not yet: a Keycloak login theme in the brand. Then code names
      (`playground_helpers` with an alias, `playgroundctl`, `PLAYGROUND_*`),
      then names that hold state (hosts, realm, OpenBao paths, Gitea, the
      cluster), best at the deployable build. A branding check before the
      name reaches customer-facing pages.
- [ ] The deployable layout: images built from a mono repository with
      versioned packages, deployment in a separate Kubernetes repository with
      Helmsman and sops; and which identity provider production uses.
