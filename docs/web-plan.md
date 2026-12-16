# The widget server's front end: TypeScript, in modules

The widget server's browser code (the `<pg-widget>` and `<pg-dashboard>` elements host pages embed, the
gallery and the dashboard builder) grew to about 5,200 lines of plain JavaScript in a few files of 1,600+
lines each, with no types and no tests. It will grow a lot more, so it moves to TypeScript, in modules, in
four steps. Each step is committed, deployed and checked in the browser before the next.

## Where things are

```
platform/widgets-server/
  web/
    src/                 TypeScript sources
      embed.ts           <pg-widget>, <pg-dashboard> (host pages load it as /embed.js)
      embed/             its modules: widget/, dashboard/, types, theme, format, markdown, api
      builder.ts         the dashboard builder (gallery: /dashboards, /d/<name>): the entry
      builder/           its modules: state, edit, page, palette, stage, snap, preview, inspector,
                         problems, history, publish, changes, dialogs, panels, list, layout, api, types
      gallery.ts         the gallery pages
      gallery-api.ts     the gallery API's answers (types only), for the gallery and the builder
      ui.ts              shared class strings and DOM helpers (bundled into builder and gallery)
      blocks/chart.ts    ECharts blocks (loaded when a widget has a chart)
      blocks/map.ts      MapLibre blocks (loaded when a widget has a map): mount() over blocks/map/ (style,
                         legend, clicks, drill, draw, toolbar, hexagons, popup, errors, view)
      vendor.d.ts        the vendored browser libraries, typed `any` for now
    test/                unit tests of the pure parts (Node's test runner)
    build.sh             esbuild: src -> playground_widgets_server/static/js (one bundle per entry)
    test.sh              bundles test/ for Node and runs it
    package.json         dev tooling only (esbuild, typescript); node_modules is ignored
    tsconfig.json        strict
  playground_widgets_server/static/js/   built bundles (not committed)
```

- **Bundling:** esbuild, one static binary. The image gets it from `vendor.py` (checked against the npm
  registry hash; pods have no internet) and bundles in the Dockerfile. Tilt's live update syncs `web/src`
  and bundles in the pod; on a workstation `task web` installs the tooling, type checks and bundles.
- **Browser libraries** (ECharts, MapLibre, H3) stay outside the bundles: imported from `/static/vendor/...`,
  absolute paths that resolve against the widget server's own host, so they work from any host page.
- **Type checking:** `tsc` (TypeScript 7), on a workstation and in `task test` (Node is in devbox for this;
  it is not in any image).
- The gallery's Tailwind build reads `web/src` for class names (`styles/app.css`).

## Steps

1. **Toolchain** (done 16 Dec): esbuild, tsc, devbox, Tilt, Dockerfile; the files moved to `.ts` as they were,
   each marked `@ts-nocheck` so nothing changes in behaviour.
2. **embed.ts into modules**, typed (done 16 Dec): the two elements, filters, drawers, the canvas layout (auto height),
   formatting, markdown, the block renderers (one module per block type), styles. Types for the layout JSON
   (`Dashboard`, `Layout`, `Item`, `Filter`, `Drawer`) and the render JSON (`Block` by type), shared with the
   builder.
3. **builder.ts into modules**, typed (done 16 Dec): state and undo, the API client, the stage (canvas, drag,
   snap), the palette, the inspector, history and versions, dialogs, publishing. `builder.ts` is the entry;
   the modules are in `src/builder/` (`state.ts` holds `S`, `edit.ts` every change, `page.ts` the page).
4. **Strict everywhere and unit tests** (done 16 Dec): no `@ts-nocheck` left; `any` only for what the vendored
   libraries hand back (ECharts, MapLibre, H3). Tests for the pure parts in `web/test/` (auto height `tops`,
   `fmt`, markdown `parse`, what a draft `changes`): `test.sh` bundles them with esbuild and runs Node's own
   test runner (no test dependencies), in `task web` and `task test`.
   Shared types: `embed/types.ts` describes every block the API sends, charts and maps included (with
   GeoJSON and tile overlays), and `gallery-api.ts` the gallery API's answers (widgets, parameters, tenants,
   embed keys) for the gallery and the builder alike. Both follow the Python side, and an SDK test
   (`test_the_front_end_types_know_every_field_sent`) fails when a block or a widget description sends a
   field they don't declare.
