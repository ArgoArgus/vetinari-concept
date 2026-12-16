// fmt (embed/format.ts): run with TZ=UTC and an en-US locale (test.sh).
import {test} from "node:test";
import assert from "node:assert/strict";
import {fmt} from "../src/embed/format";

test("nothing is a dash", () => {
  for (const v of [null, undefined, ""]) assert.equal(fmt(v, "int"), "—");
  assert.equal(fmt(0, "int"), "0");
});

test("numbers", () => {
  assert.equal(fmt(1234.5, "int"), "1,235");
  assert.equal(fmt(1234, "decimal:2"), "1,234.00");
  assert.equal(fmt(0.256, "percent:1"), "25.6%");
  assert.equal(fmt(0.256, "percent"), "26%");
  assert.equal(fmt(1234567, "compact"), "1.2M");
  // no format: 2 decimals under 10, 1 above
  assert.equal(fmt(3.14159), "3.14");
  assert.equal(fmt(123.456), "123.5");
});

test("currency: a code, compact, and none (a plain whole number)", () => {
  assert.equal(fmt(1234.4, "currency:USD"), "$1,234");
  assert.equal(fmt(1500000, "currency:USD:compact"), "$1.5M");
  assert.equal(fmt(1234.4, "currency"), "1,234");
  assert.equal(fmt(5, "currency:not-a-code"), "5");     // Intl refuses it: the value as is
});

test("dates, booleans and text", () => {
  assert.equal(fmt("2026-03-05", "date"), "Mar 5, 2026");
  assert.equal(fmt("2026-03-05T14:30:00Z", "datetime"), "Mar 5, 2026, 2:30 PM");
  assert.equal(fmt("not a date", "date"), "not a date");
  assert.equal(fmt(true), "Yes");
  assert.equal(fmt(false, "int"), "No");
  assert.equal(fmt("Durban", "int"), "Durban");
});
