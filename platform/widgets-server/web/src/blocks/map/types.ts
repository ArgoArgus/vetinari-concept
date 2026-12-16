/** What the map's modules share: plain JSON for MapLibre, the colours a map is drawn with, and the state one
 *  map's parts (clicks, drilling, drawing, the key) work on together. */

import type {BlockCtx, MapBlock, Params} from "../../embed/types";

/** A MapLibre expression, layer or paint (plain JSON). */
export type Expr = unknown[];
export type Json = Record<string, unknown>;

/** A map, feature, event or control as MapLibre hands it over: untyped, like the library itself (src/vendor.d.ts). */
export type MapValue = any;

/** What a map is drawn with now: the theme, the page's colours and number formats, and the tile hosts this
 *  render may use. Read from the page (look() in util.ts) whenever the map is styled, so a theme change follows. */
export interface Look {
  dark: boolean;
  palette: string[];
  primary: string;
  surface: string;
  fmt: BlockCtx["fmt"];
  tileHosts: string[];
}

/** How the widget's own points and shapes are coloured and sized. */
export interface Paints { shaded: boolean; radius: Expr; cats: [unknown, string][]; range?: [string, string]; colorExpr: unknown }

/** One layer of the key (and of the layer switch): the MapLibre layers it shows or hides, and its key entries (HTML). */
export interface LayerGroup { key: string; name: string; ids: string[]; parts: string[] }

/** A drill level: the boundary clicked into. */
export interface Crumb { id?: unknown; name: string; skip?: boolean }

/** One map's state, shared by its parts. */
export interface Shared {
  map: MapValue;
  b: MapBlock;
  ctx: BlockCtx;
  box: HTMLElement;
  /** drawing an area (clicks wait), and when the last one ended (its last pointer-up also reports a click) */
  drawing: boolean;
  drewAt: number;
  popup: { remove(): unknown } | null;
  closePopup(): void;
  /** mark a tile feature selected (a clicked area); null: none */
  highlight(f: MapValue): void;
  /** tell the widget what was selected: every parameter this map emits is cleared, then `own` set */
  emit(row: Record<string, unknown>, own: Params | null): void;
}
