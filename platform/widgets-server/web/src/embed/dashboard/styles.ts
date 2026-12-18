/** <pg-dashboard>'s styles: the board, top bar, canvas, cells, filters and drawers (a constructed sheet). */

const DASH_CSS = `
*, *::before, *::after { box-sizing: border-box; }
:host { display: block; position: relative; height: 100%; min-height: 420px; min-width: 0;
  --_font: var(--pg-font, var(--font-family-base, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif));
  --_primary: var(--pg-primary, var(--color-cprimary-500, #007BC2));
  --_accent: var(--pg-accent, var(--color-cprimary, #1EAFFB));
  --_radius: var(--pg-radius, 10px); }
:host([hidden]) { display: none; }
.pgd { position: relative; height: 100%; font: 14px/1.45 var(--_font); color: var(--_ink);
  --_ink: var(--pg-ink, var(--color-on-surface-strong, #171717));
  --_muted: var(--pg-muted, var(--color-on-surface, #525252));
  --_line: var(--pg-line, var(--color-outline, #e5e5e5));
  --_panel: var(--pg-panel, rgba(255, 255, 255, .9)); --_canvas: var(--pg-canvas, transparent);
  --_field: var(--pg-field, #ffffff); --_bar: var(--pg-bar, var(--_panel)); color-scheme: light; }
.pgd.dark { color-scheme: dark; --_field: var(--pg-field-dark, rgba(255, 255, 255, .06)); --_ink: var(--pg-ink-dark, var(--color-on-surface-dark-strong, #ffffff));
  --_muted: var(--pg-muted-dark, var(--color-on-surface-dark, #a3a3a3));
  --_line: var(--pg-line-dark, var(--color-outline-dark, #333333));
  --_panel: var(--pg-panel-dark, rgba(0, 0, 0, .62)); }
.board { display: flex; flex-direction: column; height: 100%; overflow: hidden; background: var(--_canvas); }
.area { position: relative; flex: 1 1 auto; min-height: 0; }
.topbar { flex: none; position: relative; z-index: 30; display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px;
  padding: 8px 14px; background: var(--_bar); border-bottom: 1px solid var(--_line); backdrop-filter: blur(8px); }
/* A canvas taller than the board (rows below the fold) scrolls; the top bar and the drawers stay put. */
.canvas { position: absolute; inset: 0; overflow: auto; overscroll-behavior: contain; transition: left .2s ease, right .2s ease; }
.cell { position: absolute; min-width: 0; }
.cell.fill > pg-widget { height: 100%; }
/* A gutter between cards: a framed widget in a cell of a set height sits inset from the cell's edges (the builder
   draws the same inset, CARD_GAP). Frameless widgets (over a map, say) keep their cell's exact edges. */
.cell.card { padding: 5px; box-sizing: border-box; }
.derived .canvas { display: flex; flex-direction: column; gap: 8px; overflow: auto; padding: 8px; }
.derived .cell { position: relative; inset: auto !important; width: auto !important; height: auto !important; }
.derived .cell.fill { flex: 1 1 auto; min-height: 320px; margin: -8px -8px 0; }
.derived .cell.fill > pg-widget { position: absolute; inset: 0; }
.surface { background: var(--_panel); color: var(--_ink); border: 1px solid color-mix(in srgb, var(--_line) 70%, transparent);
  border-radius: var(--_radius); box-shadow: 0 12px 32px rgba(0, 0, 0, .28); backdrop-filter: blur(8px); }
.filters { display: grid; gap: 12px; }
.filters.box { padding: 14px; }
.filters .head { font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .06em; color: var(--_muted); }
.filters.row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; }
.filter { display: grid; gap: 5px; min-width: 0; font-size: 12px; font-weight: 600; color: var(--_ink); }
.filters.row .filter { display: flex; align-items: center; gap: 8px; }
.filter .pick { display: flex; gap: 6px; min-width: 0; }
.filter .drop { position: relative; display: block; min-width: 0; flex: 1 1 auto; }
.filter .drop::after { content: ""; position: absolute; right: 11px; top: 50%; width: 6px; height: 6px; margin-top: -5px;
  border: solid var(--_muted); border-width: 0 1.5px 1.5px 0; transform: rotate(45deg); pointer-events: none; }
.filter select, .filter input { font: 500 13px/1.3 var(--_font); color: var(--_ink); background: var(--_field);
  border: 1px solid var(--_line); border-radius: calc(var(--_radius) - 2px); padding: 6px 30px 6px 10px; min-width: 0;
  width: 100%; max-width: 100%; appearance: none; -webkit-appearance: none; cursor: pointer; }
.filters.row .filter select { width: auto; min-width: 150px; max-width: 260px; }
.filter input { cursor: text; padding-right: 10px; width: 130px; flex: none; }
.filter select:hover { border-color: color-mix(in srgb, var(--_accent) 60%, var(--_line)); }
.filter select:focus-visible, .filter input:focus-visible { outline: 2px solid var(--_accent); outline-offset: 1px; }
.filter select.set { border-color: var(--_accent); box-shadow: inset 0 0 0 1px var(--_accent); }
.derived .filters.box { padding: 10px 12px; }
/* A narrow top bar (a phone): the filters fold behind a button; open, in two columns, label above. */
.topbar { container-type: inline-size; }
.topbar .fold { display: none; }
@container (max-width: 600px) {
  .topbar .fold { display: inline-flex; align-items: center; gap: 6px; font: 600 13px var(--_font); color: var(--_ink);
    background: var(--_field); border: 1px solid var(--_line); border-radius: calc(var(--_radius) - 2px); padding: 6px 12px;
    cursor: pointer; }
  .topbar .fold::after { content: ""; width: 6px; height: 6px; margin: -3px 0 0 2px; border: solid var(--_muted);
    border-width: 0 1.5px 1.5px 0; transform: rotate(45deg); }
  .topbar.open .fold::after { transform: rotate(225deg); margin-top: 3px; }
  /* to the filters' own height (interpolate-size, on them: a container query can't style the container itself;
     a ceiling far above their height made the opening a snap) */
  .topbar > .filters { interpolate-size: allow-keywords; overflow: hidden; height: auto; transition: height .28s ease, opacity .22s ease, margin .28s ease; }
  .topbar:not(.open) > .filters { height: 0; opacity: 0; margin-top: -8px; pointer-events: none; }
}
@container (max-width: 600px) {
  .filters.row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px 10px; width: 100%; }
  .filters.row .filter { display: grid; gap: 4px; }
  .filters.row .filter:has(input) { grid-column: 1 / -1; }
  .filters.row .filter select { width: 100%; min-width: 0; max-width: none; }
  .filter input { width: 40%; }
}
.drawer { position: absolute; z-index: 20; top: 16px; max-height: calc(100% - 32px); width: var(--w, 380px);
  max-width: calc(100% - 32px); display: flex; flex-direction: column; overflow: hidden; }
.drawer.right { right: 16px; } .drawer.left { left: 16px; }
.drawer[hidden] { display: none; }
/* Beside the canvas (push) and over it (overlay) look the same: a full-height panel at the edge. Over it, a soft
   shadow on the inner edge says the canvas carries on underneath. */
.drawer.push, .drawer.overlay { top: 0; bottom: 0; max-height: none; max-width: 60%; border-radius: 0; box-shadow: none; }
.drawer.push.right, .drawer.overlay.right { right: 0; border-width: 0 0 0 1px; }
.drawer.push.left, .drawer.overlay.left { left: 0; border-width: 0 1px 0 0; }
.drawer.overlay.right { box-shadow: -8px 0 24px -12px rgba(0, 0, 0, .35); }
.drawer.overlay.left { box-shadow: 8px 0 24px -12px rgba(0, 0, 0, .35); }
.drawer.sheet { top: auto; bottom: 8px; left: 8px; right: 8px; width: auto; max-width: none; max-height: 60%; }
.drawer .bar { display: flex; align-items: center; gap: 8px; padding: 10px 12px 0 16px; min-height: 36px; }
.drawer .bar .title { font-size: 16px; font-weight: 700; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.drawer .bar .back { flex: 1; text-align: left; }
.drawer .body { overflow: auto; padding: 12px 16px 16px; flex: 1 1 auto; min-height: 0; }
.drawer .state { display: grid; gap: 14px; align-content: start; }
.drawer .state[hidden] { display: none; }
.drawer pg-widget { --pg-surface: transparent; --pg-surface-dark: transparent; }
/* Closing slides a side drawer out past its edge (over the canvas or beside it alike), leaving a strip with its
   button; its content keeps its width meanwhile (no reflow) and is hidden once it's out. */
.drawer:not(.sheet) { transition: transform .2s ease; }
.drawer.right:not(.sheet).closed { transform: translateX(calc(100% - 44px)); }   /* DRAWER_STRIP */
.drawer.left:not(.sheet).closed { transform: translateX(calc(-100% + 44px)); }
.drawer:not(.sheet).closed .body, .drawer:not(.sheet).closed .bar > :not(.toggle) { visibility: hidden; transition: visibility 0s .2s; }
.drawer:not(.sheet).closed .toggle { position: absolute; top: 8px; }
.drawer.right:not(.sheet).closed .toggle { left: 8px; } .drawer.left:not(.sheet).closed .toggle { right: 8px; }
@media (prefers-reduced-motion: reduce) { .drawer, .canvas, .drawer .body, .topbar > .filters { transition: none !important; animation: none !important; } }
.drawer.sheet.closed { width: auto; }
/* A bottom sheet slides up when it appears, and its body folds and unfolds rather than jumping. */
.drawer.sheet { animation: pg-sheet-in .25s ease; }
@keyframes pg-sheet-in { from { transform: translateY(24px); opacity: 0; } }
.drawer.sheet .body { max-height: 60vh; transition: max-height .25s ease, opacity .2s ease, padding .25s ease; }
.drawer.sheet.closed .body { max-height: 0; opacity: 0; padding-top: 0; padding-bottom: 0; overflow: hidden; }
.drawer.sheet.closed .bar > :not(.toggle) { display: none; }
.drawer.sheet.closed .bar { padding: 6px; }
.drawer.sheet.closed .bar > .title, .drawer.sheet.closed .bar > .back { display: block; }
button { font: inherit; color: inherit; }
.back { background: none; border: 0; padding: 0; color: var(--_accent); font-weight: 600; cursor: pointer; }
.toggle { background: none; border: 1px solid var(--_line); border-radius: 6px; width: 28px; height: 28px; cursor: pointer;
  display: grid; place-items: center; color: var(--_muted); flex: none; }
.toggle:hover { color: var(--_ink); border-color: var(--_accent); }
.notice { display: grid; place-items: center; height: 100%; padding: 24px; color: var(--_muted); text-align: center; }
.notice b { display: block; color: var(--_ink); margin-bottom: 4px; }
/* The dashboard's controls (Export, and more to come): the top bar's end, or a bar of their own. */
.pgd { --_popover: var(--pg-popover, linear-gradient(var(--_panel), var(--_panel)), #ffffff); }
.pgd.dark { --_popover: var(--pg-popover-dark, linear-gradient(var(--_panel), var(--_panel)), #121212); }
.controls { display: flex; align-items: center; gap: 6px; margin-left: auto; }
.topbar.controls-only { justify-content: flex-end; padding-top: 6px; padding-bottom: 6px; }
.control { display: inline-flex; align-items: center; gap: 6px; font: 600 13px/1.3 var(--_font); color: var(--_ink);
  background: var(--_field); border: 1px solid var(--_line); border-radius: calc(var(--_radius) - 2px); padding: 6px 12px;
  cursor: pointer; }
.control:hover { border-color: color-mix(in srgb, var(--_accent) 60%, var(--_line)); }
.control:focus-visible { outline: 2px solid var(--_accent); outline-offset: 1px; }
.control svg { color: var(--_muted); }
@container (max-width: 600px) { .control span { display: none; } .control { padding: 6px 9px; } }
/* Export: a dialog in the top layer, in the dashboard's colours */
dialog.export { width: min(640px, 94vw); max-height: 90vh; padding: 0; margin: auto; border: 1px solid var(--_line);
  border-radius: calc(var(--_radius) + 4px); background: var(--_popover); color: var(--_ink); font: 14px/1.45 var(--_font);
  box-shadow: 0 30px 80px -20px rgba(0, 0, 0, .55); overflow: hidden; }
dialog.export[open] { display: flex; }
dialog.export::backdrop { background: rgba(10, 10, 14, .55); backdrop-filter: blur(4px); }
.export-form { display: flex; flex-direction: column; width: 100%; min-height: 0; }
.export-head { display: flex; align-items: center; gap: 12px; padding: 12px 12px 12px 22px; border-bottom: 1px solid var(--_line); }
.export-head h2 { flex: 1; margin: 0; font-size: 17px; font-weight: 700; }
.export-head h2:focus { outline: none; }
.export-head .x { width: 34px; height: 34px; border: 0; border-radius: 9px; background: none; color: var(--_muted); cursor: pointer; }
.export-head .x:hover { color: var(--_ink); background: color-mix(in srgb, var(--_ink) 9%, transparent); }
.export-body { overflow: auto; padding: 6px 22px 10px; min-height: 0; }
.export-body section { padding: 14px 0; border-bottom: 1px solid color-mix(in srgb, var(--_line) 70%, transparent); }
.export-body section:last-child { border-bottom: 0; }
.export-body h3 { margin: 0 0 8px; font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .06em; color: var(--_muted); }
.export-body .note { margin: -4px 0 10px; font-size: 12px; color: var(--_muted); }
.export-body .filters { grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); }
.checks { display: flex; flex-wrap: wrap; gap: 6px 18px; }
.checks + .checks { margin-top: 8px; }
.checks.cols { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); }
.check { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; cursor: pointer; min-width: 0; }
.check span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.check input { accent-color: var(--_accent); margin: 0; flex: none; }
.export-foot { display: flex; align-items: center; justify-content: flex-end; gap: 8px; padding: 12px 22px;
  border-top: 1px solid var(--_line); }
.export-foot .status { flex: 1; margin: 0; font-size: 12px; color: var(--_muted); }
.export-foot button { font: 600 13px var(--_font); border-radius: calc(var(--_radius) - 2px); padding: 8px 14px; cursor: pointer;
  border: 1px solid var(--_line); background: var(--_field); color: var(--_ink); }
.export-foot button.primary { background: var(--_accent); border-color: var(--_accent); color: #fff; }
.export-foot button:disabled { opacity: .6; cursor: progress; }
`;

let DASH_SHEET: CSSStyleSheet | null = null;
export function dashSheet(): CSSStyleSheet {
  if (!DASH_SHEET) { DASH_SHEET = new CSSStyleSheet(); DASH_SHEET.replaceSync(DASH_CSS); }
  return DASH_SHEET;
}
