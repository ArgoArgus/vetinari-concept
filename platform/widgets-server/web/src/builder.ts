/** The dashboard builder (gallery → Dashboards; docs/dashboards-plan.md). Two pages:
 *  - /dashboards: every dashboard, and a new one (blank, or a copy): builder/list.ts.
 *  - /d/<name>: a palette of widgets, a canvas per device type (drag, move and resize on a grid of 48 columns and
 *    8px rows), left/right drawers and their states, an inspector for what is selected, a live preview (as a
 *    tenant), autosaved drafts, publishing (checked against main), history and roll back, and who sees it (rules).
 *  Dashboard editors (Keycloak dashboard-editors or playground-admins) change things; other staff look.
 *
 *  builder/: state.ts (the state S and helpers on it), edit.ts (changes, undo, saving), page.ts (the page, the
 *  toolbar, keys), palette.ts, stage.ts (+ snap.ts, preview.ts), inspector.ts (+ problems.ts, history.ts),
 *  publish.ts, dialogs.ts. Styling: Tailwind utility classes; the repeated ones in C (ui.ts). Elements the code
 *  looks up carry js-* classes. */

import {listPage} from "./builder/list";
import {dashboardPage} from "./builder/page";

if (document.body.dataset.page === "dashboards") void listPage();
if (document.body.dataset.page === "dashboard") void dashboardPage();
