// The markdown subset (embed/markdown.ts parse): what becomes what, and that links are https only.
import {test} from "node:test";
import assert from "node:assert/strict";
import {parse} from "../src/embed/markdown";

test("inline marks", () => {
  assert.deepEqual(parse("a **b** *c* `d` e"), [{kind: "p", inline: [
    {kind: "text", text: "a "}, {kind: "strong", text: "b"}, {kind: "text", text: " "}, {kind: "em", text: "c"},
    {kind: "text", text: " "}, {kind: "code", text: "d"}, {kind: "text", text: " e"}]}]);
});

test("links are https only; anything else keeps just its text", () => {
  assert.deepEqual(parse("[docs](https://example.org/x)")[0], {kind: "p", inline: [{kind: "link", text: "docs", href: "https://example.org/x"}]});
  for (const href of ["http://example.org", "javascript:void0", "/relative"])
    assert.deepEqual(parse(`[x](${href})`)[0], {kind: "p", inline: [{kind: "text", text: "x"}]});
  // the link pattern stops at the first ")": no link, whatever is left over is text
  const js = parse("[x](javascript:alert(1))")[0];
  assert.ok(js.kind === "p" && js.inline.every((i) => i.kind === "text"));
});

test("paragraphs and lists", () => {
  assert.deepEqual(parse("one\ntwo\n\n- a\n* b\n\n\nlast"), [
    {kind: "p", inline: [{kind: "text", text: "one two"}]},
    {kind: "ul", items: [[{kind: "text", text: "a"}], [{kind: "text", text: "b"}]]},
    {kind: "p", inline: [{kind: "text", text: "last"}]}]);
  // a paragraph with one list line is a paragraph
  assert.equal(parse("intro\n- a")[0].kind, "p");
});

test("HTML stays text, and nothing is nothing", () => {
  assert.deepEqual(parse("<b>x</b>"), [{kind: "p", inline: [{kind: "text", text: "<b>x</b>"}]}]);
  assert.deepEqual(parse(null), []);
  assert.deepEqual(parse("  \n\n "), []);
});
