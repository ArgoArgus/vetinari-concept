/** The dashboard grid: a freeform canvas of GRID columns and rows of ROW px (the builder uses the same). */
export const GRID = 48, ROW = 8;
/** What a closed drawer leaves showing: its toggle (the .closed transform in the CSS). */
export const DRAWER_STRIP = 44;
/** An auto-height item's height in the layout (the builder draws it so): see flow.ts. */
export const AUTO_ROWS = 12;
export const DEVICES = ["desktop", "tablet", "phone"] as const;
/** What a dashboard passes on to its widgets. */
export const PASS = ["theme", "embed-key", "api", "ref", "params"];

export const asList = <T>(v: T | T[] | null | undefined): T[] => (Array.isArray(v) ? v : v === null || v === undefined ? [] : [v]);
