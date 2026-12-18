/** Which attributes of <pg-widget> are its own (not widget parameters). */

export const RESERVED = new Set(["name", "theme", "embed-key", "api", "ref", "params", "loading", "header", "follow",
  "class", "style", "id", "slot", "hidden", "title", "lang", "dir", "tabindex", "part", "is",
  // what frameworks put on custom elements (React 18 writes className as "classname")
  "classname", "htmlfor", "key", "frameless", "fill", "map-controls", "empty", "errors", "actions"]);
// (playground_helpers.widgets._widget.HOST_ATTRIBUTES mirrors this list: a test compares them.)

/** An attribute's parameter name: station-id -> station_id. */
export const snake = (attr: string): string => attr.replace(/-/g, "_");
