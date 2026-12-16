// What a draft changes against the published version, in words (builder/changes.ts).
import {test} from "node:test";
import assert from "node:assert/strict";
import {changes} from "../src/builder/changes";
import type {EditorLayout} from "../src/builder/types";

const base = (): EditorLayout => ({
  title: "Pulse", audience: "tenant", filters: [{id: "region", label: "Region"}],
  layouts: {
    desktop: {
      canvas: [{id: "map", widget: "demo-map", x: 0, y: 0, w: 48, h: "fill"}, {id: "mix", widget: "demo-mix", x: 0, y: 0, w: 16, h: 40}],
      right: {width: 380, mode: "overlay", open: true, states: [{id: "default", title: "", when: null, items: [{id: "trend", widget: "demo-trend"}]}]},
    },
    phone: {derived_from: "desktop"},
  },
});
const edit = (fn: (l: EditorLayout) => void): string[] => { const b = base(); fn(b); return changes(base(), b); };

test("none, and the first version", () => {
  assert.deepEqual(changes(base(), base()), []);
  assert.deepEqual(changes(null, base()), ["The first version"]);
});

test("the dashboard's own settings and filters", () => {
  assert.deepEqual(edit((l) => { l.title = "Pulse 2"; l.audience = "internal"; }), ["Title changed", "Who it's for changed"]);
  assert.deepEqual(edit((l) => { l.filters = [{id: "region", label: "Area"}, {id: "type", label: "Type"}]; }),
    ['Filter "Area" changed', 'Filter "Type" added']);
  assert.deepEqual(edit((l) => { l.filters = []; }), ['Filter "Region" removed']);
});

test("items: added, moved, their settings, removed (named by the given title)", () => {
  const b = base();
  const canvas = b.layouts.desktop.canvas!;
  canvas[1].x = 16;
  canvas[1].attrs = {frameless: true};
  canvas.push({id: "pulse", widget: "demo-pulse", x: 0, y: 40, w: 48, h: "auto"});
  b.layouts.desktop.right!.states[0].items = [];
  assert.deepEqual(changes(base(), b, (sp) => `<${sp.id}>`), [
    "Desktop: <mix> moved or resized", "Desktop: <mix>'s settings changed", "Desktop: <pulse> added to the canvas",
    "Desktop: <trend> removed from the right drawer (default)"]);
});

test("an item moved between places", () => {
  assert.deepEqual(edit((l) => {
    const d = l.layouts.desktop;
    d.right!.states[0].items = [];
    d.canvas!.push({id: "trend", widget: "demo-trend", x: 0, y: 40, w: 16, h: 30});
  }), ["Desktop: demo-trend moved to the canvas"]);
});

test("drawers and the top bar", () => {
  assert.deepEqual(edit((l) => { const r = l.layouts.desktop.right!; r.width = 420; r.mode = "push"; r.open = false; }), [
    "Desktop: Right drawer now beside the canvas", "Desktop: Right drawer 380px → 420px wide", "Desktop: Right drawer closed at first"]);
  assert.deepEqual(edit((l) => { l.layouts.desktop.right!.states.push({id: "ward", title: "Ward", when: {from: "map", param: "ward"}, items: []}); }),
    ['Desktop: Right drawer state "Ward" added']);
  assert.deepEqual(edit((l) => { delete l.layouts.desktop.right; l.layouts.desktop.top = {items: []}; }),
    ["Desktop: demo-trend removed from the right drawer (default)", "Desktop: Top bar added", "Desktop: Right drawer removed"]);
});

test("devices: laid out by hand, or following the desktop again", () => {
  assert.deepEqual(edit((l) => { l.layouts.phone = {canvas: []}; }), ["Phone laid out by hand"]);
  const hand = base();
  hand.layouts.phone = {canvas: []};
  assert.deepEqual(changes(hand, base()), ["Phone follows the desktop layout again"]);
});

test("only the order changed", () => {
  assert.deepEqual(edit((l) => { l.layouts.desktop.canvas!.reverse(); }), ["Other changes (order)"]);
});
