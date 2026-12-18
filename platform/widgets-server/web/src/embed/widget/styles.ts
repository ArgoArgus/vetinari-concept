/** <pg-widget>'s styles: one constructed sheet shared by every widget's shadow root. Themed by --pg-*
 *  custom properties on the element or an ancestor (docs: static/integration.html). */

const CSS = `
*, *::before, *::after { box-sizing: border-box; }
:host { display: block; position: relative; min-width: 0;
  --_font: var(--pg-font, var(--font-family-base, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif));
  --_primary: var(--pg-primary, var(--color-cprimary-500, #007BC2));
  --_accent: var(--pg-accent, var(--color-cprimary, #1EAFFB));
  --_secondary: var(--pg-secondary, var(--color-csecondary, #03DAC5));
  --_midnight: var(--pg-midnight, #002347);
  --_radius: var(--pg-radius, 10px);
  --_gap: var(--pg-gap, 12px);
  --_success: var(--pg-success, var(--color-success, #22c55e));
  --_danger: var(--pg-danger, var(--color-danger, #ef4444));
}
:host([hidden]) { display: none; }
/* empty="hide": nothing to show, so take no space (data-state="empty" says so to the page's own CSS too) */
:host([empty="hide"][data-state="empty"]) { display: none; }
.pg { font-family: var(--_font); font-size: 14px; line-height: 1.45; color: var(--_ink);
  -webkit-font-smoothing: antialiased;
  --_surface: var(--pg-surface, var(--color-surface, #ffffff));
  --_surface-2: var(--pg-surface-alt, var(--color-surface-alt, #fafafa));
  /* What floats over the widget (chart tooltips, map popups) is always solid: the surface laid over the theme's
     base, since a page (or a drawer) may make the surface see-through. A page can set its own: --pg-popover. */
  --_popover: var(--pg-popover, linear-gradient(var(--_surface), var(--_surface)), var(--color-surface, #ffffff));
  --_ink: var(--pg-ink, var(--color-on-surface-strong, #171717));
  --_muted: var(--pg-muted, var(--color-on-surface, #525252));
  --_line: var(--pg-line, var(--color-outline, #e5e5e5));
  /* good and bad news (deltas, sparklines, badges): the theme's success and danger, readable as text */
  --_good: color-mix(in srgb, var(--_success) 75%, var(--_ink));
  --_bad: color-mix(in srgb, var(--_danger) 85%, var(--_ink));
}
.pg.dark {
  --_surface: var(--pg-surface-dark, var(--color-surface-dark, #121212));
  --_surface-2: var(--pg-surface-alt-dark, var(--color-surface-dark-alt, #171717));
  --_popover: var(--pg-popover-dark, linear-gradient(var(--_surface), var(--_surface)), var(--color-surface-dark, #121212));
  --_ink: var(--pg-ink-dark, var(--color-on-surface-dark-strong, #ffffff));
  --_muted: var(--pg-muted-dark, var(--color-on-surface-dark, #a3a3a3));
  --_line: var(--pg-line-dark, var(--color-outline-dark, #333333));
}
.frame { background: var(--_surface); border: 1px solid var(--_line); border-radius: var(--_radius);
  padding: calc(var(--_gap) + 2px); }
:host([frameless]) .frame { background: transparent; border: 0; padding: 0; }
/* fill: the widget takes its element's height (the host sizes it, e.g. a full-screen map); a map block stretches. */
:host([fill]) { display: block; height: 100%; }
/* In a dashboard cell of a set height: the card is the cell's size, so the cards of a row end level, and content
   taller than the cell (a narrower screen wraps text) scrolls inside the card instead of running under the next. */
:host([stretch]) { height: 100%; }
:host([stretch]) .pg { height: 100%; }
:host([stretch]) .frame { height: 100%; box-sizing: border-box; overflow: auto; scrollbar-width: thin;
  scrollbar-color: transparent transparent; }
:host([stretch]:hover) .frame { scrollbar-color: color-mix(in srgb, var(--_muted) 45%, transparent) transparent; }
:host([fill]) .pg, :host([fill]) .frame { height: 100%; }
:host([fill]) .frame { display: flex; flex-direction: column; box-sizing: border-box; }
:host([fill]) .grid { flex: 1 1 auto; min-height: 0; grid-auto-rows: minmax(0, 1fr); }
:host([fill]) .block-map { display: flex; flex-direction: column; min-height: 0; }
:host([fill]) .block-map .map { flex: 1 1 auto; height: auto !important; min-height: 200px; }
:host([fill][frameless]) .block-map { padding: 0; border: 0; border-radius: 0; background: transparent; }
.head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; margin: 0 0 var(--_gap); }
.head h2 { font-size: 15px; font-weight: 700; margin: 0; color: var(--_ink); letter-spacing: -0.01em; }
.head .meta { font-size: 11px; color: var(--_muted); white-space: nowrap; }
/* actions="view save": small icon buttons, in the header's end or floating in the frame's top right corner */
.head-end { display: flex; align-items: center; gap: 8px; margin-left: auto; align-self: center; }
.frame { position: relative; }
.tools { display: flex; gap: 2px; }
.tools .tool { display: grid; place-items: center; width: 28px; height: 28px; padding: 0; border: 0; border-radius: 7px;
  background: transparent; color: var(--_muted); cursor: pointer; transition: background .15s, color .15s; }
.tools .tool:hover { color: var(--_ink); background: color-mix(in srgb, var(--_ink) 9%, transparent); }
.tools .tool:focus-visible { outline: 2px solid var(--_primary); outline-offset: 1px; }
.tools .tool.busy { opacity: .5; cursor: progress; }
/* clear of a drawer over the widget (a dashboard sets --pg-inset-right on a map under its sidebar) */
.tools.float { position: absolute; top: 8px; right: calc(8px + var(--pg-inset-right, 0px)); z-index: 6; padding: 2px; background: var(--_popover);
  border: 1px solid var(--_line); border-radius: 9px; box-shadow: 0 4px 14px rgba(0, 0, 0, .18);
  opacity: 0; transform: translateY(-2px); transition: opacity .15s, transform .15s, right .2s; }
.tools.float.below-map-controls { top: 120px; }
:host(:hover) .tools.float, .tools.float:focus-within { opacity: 1; transform: none; }
@media (hover: none) { .tools.float { opacity: 1; transform: none; } }
/* View: the widget larger, in a modal (the top layer): a bar with its title and buttons over the widget, frameless */
dialog.view { width: min(1180px, 94vw); max-width: none; max-height: 92vh; padding: 0; margin: auto;
  border: 1px solid var(--_line); border-radius: calc(var(--_radius) + 4px); background: var(--_popover); color: var(--_ink);
  overflow: hidden; box-shadow: 0 30px 80px -20px rgba(0, 0, 0, .55); font-family: var(--_font); }
dialog.view[open] { display: flex; flex-direction: column; animation: pg-view-in .18s ease; }
dialog.view::backdrop { background: rgba(10, 10, 14, .55); backdrop-filter: blur(4px); }
dialog.view .view-head { display: flex; align-items: center; gap: 12px; flex: none; padding: 12px 12px 12px 24px;
  border-bottom: 1px solid var(--_line); }
dialog.view .view-head h2 { flex: 1; min-width: 0; margin: 0; font-size: 17px; font-weight: 700; letter-spacing: -0.01em;
  color: var(--_ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
dialog.view .view-head h2:focus { outline: none; }
dialog.view .view-head .tools { gap: 4px; }
dialog.view .view-head .tool { width: 34px; height: 34px; border-radius: 9px; }
dialog.view .view-head .tool:focus-visible { outline-offset: -2px; }
dialog.view .view-body { flex: 1 1 auto; min-height: 0; overflow: auto; padding: 24px; }
dialog.view.tall { height: 88vh; }
dialog.view.tall .view-body { display: flex; padding: 0; }
dialog.view.tall .view-body > pg-widget { flex: 1 1 auto; min-height: 0; }
@keyframes pg-view-in { from { opacity: 0; transform: translateY(8px) scale(.98); } }
@media (prefers-reduced-motion: reduce) { dialog.view[open] { animation: none; } .tools.float { transition: none; } }
.grid { display: grid; gap: var(--_gap); grid-template-columns: repeat(var(--cols, 2), minmax(0, 1fr)); }
.narrow .grid { grid-template-columns: minmax(0, 1fr); }
.block { min-width: 0; background: var(--_surface-2); border: 1px solid var(--_line); border-radius: calc(var(--_radius) - 2px);
  padding: 12px; }
.block-kpi, .block-text { background: transparent; border: 0; padding: 0; }
.block.span-2 { grid-column: span 2; } .block.span-3 { grid-column: span 3; } .block.span-full { grid-column: 1 / -1; }
.narrow .block { grid-column: auto !important; }
.block h3 { font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .04em; color: var(--_muted);
  margin: 0 0 8px; }
.kpis { display: grid; gap: var(--_gap); grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); }
/* Even rows: 4 tiles as 4 or 2+2, 6 as 6, 3+3 or 2+2+2 (never 3+1 or 5+1), by the room the block has. */
.block-kpi { container-type: inline-size; }
.kpis.n4 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.kpis.n6 { grid-template-columns: repeat(6, minmax(0, 1fr)); }
@container (max-width: 560px) { .kpis.n4 { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@container (max-width: 860px) { .kpis.n6 { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@container (max-width: 440px) { .kpis.n6 { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.kpi-item { background: var(--_surface-2); border: 1px solid var(--_line); border-radius: calc(var(--_radius) - 2px);
  padding: 10px 12px; min-width: 0; border-left: 3px solid var(--_primary); }
.kpi-label { font-size: 12px; color: var(--_muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kpi-item { container-type: inline-size; }
/* A finding: what to take from the block it sits with, in a few words, larger than the text around it. */
.md.finding { font-size: 15px; font-weight: 600; line-height: 1.35; color: var(--_ink); letter-spacing: -0.005em; }
.md.finding strong { color: var(--_primary); }
/* A figure never breaks ("ZAR 175.6 / M"): it shrinks with its tile instead. */
.kpi-value { font-size: clamp(15px, 15cqi, 22px); font-weight: 700; color: var(--_ink); letter-spacing: -0.02em;
  line-height: 1.2; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kpi-value.words { font-size: 17px; letter-spacing: -0.01em; line-height: 1.3; hyphens: auto; white-space: normal; }
.kpi-caption { font-size: 12px; color: var(--_muted); margin-top: 2px; }
.delta { font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
.delta.good, .spark.good { color: var(--_good); } .delta.bad, .spark.bad { color: var(--_bad); }
.delta.flat, .spark.flat { color: var(--_muted); }
.spark { display: block; width: 100%; height: 28px; margin-top: 6px; overflow: visible; color: var(--_primary); }
.spark .l { fill: none; stroke: currentColor; stroke-width: 1.6; vector-effect: non-scaling-stroke; stroke-linejoin: round; }
.spark .a { fill: currentColor; opacity: .12; stroke: none; } .spark circle { fill: currentColor; }
.block-text p { margin: 0 0 8px; color: var(--_ink); } .block-text p:last-child { margin-bottom: 0; }
.block-text ul { margin: 0 0 8px; padding-left: 18px; } .block-text code { font-size: 12px; background: var(--_surface-2);
  border: 1px solid var(--_line); border-radius: 4px; padding: 0 4px; }
a { color: var(--_primary); }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th { text-align: left; font-weight: 600; color: var(--_muted); font-size: 12px; padding: 6px 8px;
  border-bottom: 1px solid var(--_line); white-space: nowrap; }
td { padding: 6px 8px; border-bottom: 1px solid var(--_line); color: var(--_ink); vertical-align: top; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
tbody tr { cursor: pointer; } tbody tr:hover td { background: color-mix(in srgb, var(--_primary) 8%, transparent); }
.table-wrap { overflow-x: auto; }
.pager { display: flex; justify-content: flex-end; align-items: center; gap: 6px; margin-top: 8px; font-size: 12px;
  color: var(--_muted); }
button { font: inherit; font-size: 12px; color: var(--_ink); background: var(--_surface); border: 1px solid var(--_line);
  border-radius: 6px; padding: 2px 8px; cursor: pointer; }
button:disabled { opacity: .4; cursor: default; }
.list { list-style: none; margin: 0; padding: 0; }
.list li { display: flex; align-items: center; gap: 10px; padding: 7px 2px; border-bottom: 1px solid var(--_line);
  cursor: pointer; } .list li:last-child { border-bottom: 0; }
/* A label gets two lines before it is cut short (an action, "Add Bread & bakery at 54 locations", on a phone). */
.list .l { flex: 1; min-width: 0; } .list .t { color: var(--_ink); font-weight: 600; overflow: hidden;
  display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow-wrap: anywhere; } .list .s { color: var(--_muted); font-size: 12px; }
.list .v { font-weight: 700; font-variant-numeric: tabular-nums; }
.badge { font-size: 11px; font-weight: 600; border-radius: 999px; padding: 1px 8px;
  background: color-mix(in srgb, var(--_primary) 15%, transparent); color: var(--_primary); white-space: nowrap; }
.badge.good { background: color-mix(in srgb, var(--_good) 15%, transparent); color: var(--_good); }
.badge.bad { background: color-mix(in srgb, var(--_bad) 15%, transparent); color: var(--_bad); }
.list .dot { width: 10px; height: 10px; border-radius: 3px; flex: none; }
.list .bar { height: 5px; border-radius: 3px; background: color-mix(in srgb, var(--_line) 70%, transparent); margin-top: 5px;
  overflow: hidden; } .list .bar span { display: block; height: 100%; border-radius: 3px; background: var(--_primary);
  transition: width .4s ease; }
.chart, .map { width: 100%; }
.map { border-radius: calc(var(--_radius) - 4px); overflow: hidden; }
.skeleton .bar { height: 14px; border-radius: 6px; background: var(--_surface-2); margin: 10px 0; overflow: hidden;
  position: relative; }
.skeleton .bar::after { content: ""; position: absolute; inset: 0; transform: translateX(-100%);
  background: linear-gradient(90deg, transparent, color-mix(in srgb, var(--_line) 70%, transparent), transparent);
  animation: shimmer 1.2s infinite; }
@keyframes shimmer { to { transform: translateX(100%); } }
/* the icon centred on the message, however many lines it takes; an error (an id, a traceback under it) keeps the
   icon by its first line */
.notice { display: flex; gap: 10px; align-items: center; color: var(--_ink); }
.notice.error { align-items: flex-start; } .notice.error .msg { padding-top: 4px; }
.notice .icon { width: 28px; height: 28px; flex: none; border-radius: 50%; display: grid; place-items: center;
  font-weight: 700; background: color-mix(in srgb, var(--_primary) 15%, transparent); color: var(--_primary); }
.notice.error .icon { background: color-mix(in srgb, var(--_danger) 15%, transparent); color: var(--_danger); }
/* a markdown message (Empty) is a paragraph: no outer margins, or it sits off the icon */
.notice .msg { font-size: 13px; line-height: 20px; }
.notice .msg > :first-child { margin-top: 0; } .notice .msg > :last-child { margin-bottom: 0; }
.notice .id { font-size: 11px; color: var(--_muted); margin-top: 2px; }
.notice pre { white-space: pre-wrap; font-size: 11px; max-height: 240px; overflow: auto; color: var(--_muted); }
.warn { font-size: 11px; color: var(--_muted); margin-top: 8px; }
/* Map popups, in the widget's own colours. ".pg" first: MapLibre's stylesheet is adopted after this one, and its
   white popup would otherwise win (dark text on white in light mode, white on white in dark). */
.pg .maplibregl-popup-content { font: 12px/1.4 var(--_font); color: var(--_ink); background: var(--_popover);
  border: 1px solid var(--_line); border-radius: calc(var(--_radius) - 2px); padding: 10px 12px;
  box-shadow: 0 8px 24px rgba(0,0,0,.28); }
.pg .maplibregl-popup-content .pop-title { font-size: 13px; font-weight: 700; margin: 0 0 4px; color: var(--_ink); }
.pg .maplibregl-popup-content dl { display: grid; grid-template-columns: auto 1fr; gap: 2px 10px; margin: 0; }
.pg .maplibregl-popup-content dt { color: var(--_muted); }
.pg .maplibregl-popup-content dd { margin: 0; font-weight: 600; }
.pg .maplibregl-popup-close-button { color: var(--_muted); }
.pg .maplibregl-popup-anchor-bottom .maplibregl-popup-tip, .pg .maplibregl-popup-anchor-bottom-left .maplibregl-popup-tip,
  .pg .maplibregl-popup-anchor-bottom-right .maplibregl-popup-tip { border-top-color: var(--_line); }
.pg .maplibregl-popup-anchor-top .maplibregl-popup-tip, .pg .maplibregl-popup-anchor-top-left .maplibregl-popup-tip,
  .pg .maplibregl-popup-anchor-top-right .maplibregl-popup-tip { border-bottom-color: var(--_line); }
.pg .maplibregl-popup-anchor-left .maplibregl-popup-tip { border-right-color: var(--_line); }
.pg .maplibregl-popup-anchor-right .maplibregl-popup-tip { border-left-color: var(--_line); }
.carousel .stage { position: relative; overflow: hidden; border-radius: calc(var(--_radius) - 4px); outline: none;
  background: color-mix(in srgb, var(--_ink) 7%, var(--_surface)); touch-action: pan-y; }
.carousel .stage:focus-visible { box-shadow: 0 0 0 2px var(--_primary); }
.carousel .stage img { display: block; width: 100%; height: 100%; object-fit: var(--fit, cover); cursor: zoom-in;
  transition: opacity .2s; }
.carousel .stage img.loading { opacity: 0; }
.carousel .broken { position: absolute; inset: 0; display: grid; place-items: center; font-size: 13px; color: var(--_muted); }
.carousel .broken[hidden] { display: none; }
.carousel .nav { position: absolute; top: 50%; transform: translateY(-50%); width: 36px; height: 36px; padding: 0;
  border: 0; border-radius: 50%; display: grid; place-items: center; background: rgb(0 0 0 / .45); color: #fff;
  backdrop-filter: blur(4px); transition: background .15s; }
.carousel .nav:hover { background: rgb(0 0 0 / .65); }
.carousel .nav svg { width: 18px; height: 18px; }
.carousel .nav.prev { left: 10px; } .carousel .nav.next { right: 10px; }
.carousel .count { position: absolute; right: 10px; bottom: 10px; font-size: 11px; font-weight: 600; color: #fff;
  background: rgb(0 0 0 / .55); border-radius: 999px; padding: 2px 9px; font-variant-numeric: tabular-nums; }
.carousel .cap { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin-top: 8px;
  font-size: 13px; font-weight: 600; color: var(--_ink); min-height: 1.45em; }
.carousel .cap a { font-size: 12px; font-weight: 500; white-space: nowrap; text-decoration: none; }
.carousel .thumbs { position: relative; display: flex; gap: 6px; overflow-x: auto; margin-top: 8px; padding: 2px; scrollbar-width: thin; }
.carousel .thumbs button { flex: none; width: 68px; height: 50px; padding: 0; overflow: hidden; border-radius: 6px;
  border: 2px solid transparent; background: var(--_surface); opacity: .65; transition: opacity .15s; }
.carousel .thumbs button:hover { opacity: .9; }
.carousel .thumbs button.on { border-color: var(--_primary); opacity: 1; }
.carousel .thumbs img { display: block; width: 100%; height: 100%; object-fit: cover; }
.carousel .thumbs img.gone { visibility: hidden; }
.carousel .thumbs button { background: color-mix(in srgb, var(--_ink) 7%, var(--_surface)); }
/* map actions toolbar */
.pg-toolbar { position: absolute; top: 8px; left: 50%; transform: translateX(-50%); z-index: 3; display: flex; align-items: center;
  gap: 8px; padding: 6px 10px; border-radius: 12px; border: 1px solid rgba(212, 212, 212, .7); background: rgba(163, 163, 163, .85);
  color: #404040; box-shadow: 0 12px 32px rgba(0, 0, 0, .20); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px);
  max-width: calc(100% - 2rem); }
.pg-tool-group { display: flex; align-items: center; gap: 4px; }
.pg-tool-group + .pg-tool-group { border-left: 1px solid rgba(212, 212, 212, .7); padding-left: 8px; }
.pg-toolbar button { position: relative; display: grid; place-items: center; border: 0; border-radius: 8px; padding: 8px 12px;
  background: rgba(255, 255, 255, .85); color: #404040; cursor: pointer; transition: background .2s, color .2s, box-shadow .2s; }
.pg-toolbar button svg { width: 20px; height: 20px; }
/* A drawer over the map (a dashboard's overlay drawer): its controls, toolbar and credits stay in the part showing. */
.pg .maplibregl-ctrl-top-right, .pg .maplibregl-ctrl-bottom-right { right: var(--pg-inset-right, 0px); transition: right .2s; }
.pg .maplibregl-ctrl-top-left, .pg .maplibregl-ctrl-bottom-left { left: var(--pg-inset-left, 0px); transition: left .2s; }
.pg .maplibregl-ctrl-bottom-left, .pg .maplibregl-ctrl-bottom-right { bottom: var(--pg-inset-bottom, 0px); }

.pg-toolbar button::after { content: ""; position: absolute; left: 12px; right: 12px; bottom: 4px; height: 2px; border-radius: 999px;
  background: var(--_accent); transform: scaleX(0); transition: transform .2s; }
.pg-toolbar button:hover { background: rgba(0, 0, 0, .05); color: #171717; box-shadow: 0 0 6px rgba(0, 0, 0, .08); }
.pg-toolbar button:hover::after, .pg-toolbar button:focus-visible::after, .pg-toolbar button.active::after { transform: scaleX(1); }
.pg-toolbar button:focus-visible { outline: none; box-shadow: 0 0 0 1px rgba(115, 115, 115, .6); background: rgba(0, 0, 0, .1); }
.pg-toolbar button.active { background: rgba(0, 0, 0, .05); color: var(--_accent); filter: drop-shadow(0 0 8px rgba(0, 0, 0, .10)); }
.dark .pg-toolbar { border: 0; background: rgba(0, 0, 0, .6); color: #a3a3a3; box-shadow: 0 12px 32px rgba(0, 0, 0, .35); }
.dark .pg-toolbar button { background: transparent; color: #a3a3a3; }
.dark .pg-toolbar button::after { background: #fff; }
.dark .pg-toolbar button:hover { background: rgba(255, 255, 255, .08); color: #f5f5f5; box-shadow: 0 0 6px rgba(255, 255, 255, .05); }
.dark .pg-toolbar button.active { background: rgba(255, 255, 255, .05); color: #fff; }
.dark .pg-tool-group + .pg-tool-group { border-left-color: rgba(82, 82, 82, .5); }
.pg-toolbar-hint { position: absolute; top: 62px; left: 50%; transform: translateX(-50%); z-index: 3; font: 600 12px var(--_font);
  color: #fff; background: rgba(0, 0, 0, .62); border-radius: 999px; padding: 4px 12px; white-space: nowrap; pointer-events: none; }
@media (prefers-reduced-motion: reduce) { .pg-toolbar button, .pg-toolbar button::after { transition: none; } }
/* A narrow map (a phone; the map is the container "pgmap"): fingers pinch and drag, so the zoom and full-screen
   buttons go; the map actions are a small column in the top-right corner, clear of the key (top left). */
@container pgmap (max-width: 560px) {
  .maplibregl-ctrl-group { display: none; }
  .pg-toolbar { top: 8px; right: 8px; left: auto; transform: none; flex-direction: column; gap: 4px; padding: 4px;
    border-radius: 10px; max-width: none; }
  .pg-tool-group { flex-direction: column; gap: 4px; }
  .pg-tool-group + .pg-tool-group { border-left: 0; padding-left: 0; border-top: 1px solid rgba(212, 212, 212, .7); padding-top: 4px; }
  .dark .pg-tool-group + .pg-tool-group { border-top-color: rgba(82, 82, 82, .5); }
  .pg-toolbar button { padding: 7px; }
  .pg-toolbar button svg { width: 18px; height: 18px; }
  .pg-toolbar button::after { left: 6px; right: 6px; bottom: 3px; }
  .pg-toolbar-hint { top: auto; bottom: 12px; }
}
`;

let SHEET: CSSStyleSheet | null = null;
export function sheet(): CSSStyleSheet {
  if (!SHEET) { SHEET = new CSSStyleSheet(); SHEET.replaceSync(CSS); }
  return SHEET;
}
