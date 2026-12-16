// Auto height on the canvas (embed/dashboard/flow.ts tops): rows are 8px, an auto item is laid out 12 rows (96px).
import {test} from "node:test";
import assert from "node:assert/strict";
import {tops} from "../src/embed/dashboard/flow";
import type {ItemSpec} from "../src/embed/types";

const item = (id: string, x: number, y: number, w: number, h: ItemSpec["h"]): ItemSpec => ({id, x, y, w, h});

test("without auto items every item stays where the layout puts it", () => {
  assert.deepEqual(tops([{spec: item("a", 0, 0, 48, 10)}, {spec: item("b", 0, 12, 24, 5)}]), [0, 96]);
});

test("an auto item taller than its placeholder moves what is below it, keeping the gap", () => {
  // a: auto at row 0 (placeholder 96px), its content 200px; b 2 rows (16px) below the placeholder
  assert.deepEqual(tops([{spec: item("a", 0, 0, 48, "auto"), height: 200}, {spec: item("b", 0, 14, 48, 10)}]), [0, 216]);
});

test("a shorter one pulls what is below it up", () => {
  assert.deepEqual(tops([{spec: item("a", 0, 0, 48, "auto"), height: 40}, {spec: item("b", 0, 14, 48, 10)}]), [0, 56]);
});

test("only items in columns it shares move", () => {
  assert.deepEqual(tops([{spec: item("a", 0, 0, 24, "auto"), height: 200}, {spec: item("b", 24, 14, 24, 10)}]), [0, 112]);
});

test("the moves add up down a column", () => {
  // b moves to 216 (as above) and ends at 296 instead of 192; c, 2 rows below b, follows to 312
  assert.deepEqual(tops([{spec: item("a", 0, 0, 48, "auto"), height: 200}, {spec: item("b", 0, 14, 48, 10)},
    {spec: item("c", 0, 26, 48, 4)}]), [0, 216, 312]);
});

test("an auto item not measured yet keeps its placeholder; fill items are left alone", () => {
  assert.deepEqual(tops([{spec: item("a", 0, 0, 48, "auto")}, {spec: item("b", 0, 14, 48, 10)}, {spec: item("m", 0, 0, 48, "fill")}]),
    [0, 112, 0]);
});

test("an item that starts above another's placeholder ends is not pushed by it", () => {
  // b starts at row 6, inside a's placeholder (rows 0-12): it overlaps by design and stays
  assert.deepEqual(tops([{spec: item("a", 0, 0, 48, "auto"), height: 300}, {spec: item("b", 0, 6, 48, 4)}]), [0, 48]);
});
