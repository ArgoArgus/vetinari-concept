import {test} from "node:test";
import assert from "node:assert/strict";
import {Pdf} from "../src/embed/pdf";

const text = (b: Uint8Array) => Array.from(b, (c) => String.fromCharCode(c)).join("");

test("a PDF's cross-reference table points at each object, and pages hold their images and text", () => {
  const jpeg = {bytes: new Uint8Array([0xff, 0xd8, 0xff, 0xd9]), w: 2, h: 1};
  const pdf = new Pdf().page(842, 595).text("Category Pulse (demo) · €5", 28, 40, 18, "#111827", true).jpeg(jpeg, 28, 60, 100, 50)
    .page(842, 595).rect(0, 0, 842, 595, "#ffffff");
  pdf.goto(0).text("Page 1 of 2", 700, 580, 8, "#6b7280");
  const out = text(pdf.bytes());
  assert.ok(out.startsWith("%PDF-1.4"));
  assert.ok(out.endsWith("%%EOF\n"));
  const xref = Number(/startxref\n(\d+)/.exec(out)![1]);
  assert.ok(out.slice(xref).startsWith("xref"));
  const offsets = [...out.slice(xref).matchAll(/^(\d{10}) 00000 n $/gm)].map((m) => Number(m[1]));
  offsets.forEach((o, i) => assert.ok(out.slice(o).startsWith(`${i + 1} 0 obj`), `object ${i + 1} at ${o}`));
  assert.ok(/\/Count 2/.test(out));
  assert.ok(/\/Filter \/DCTDecode \/Length 4/.test(out));
  assert.ok(/\(Category Pulse \\\(demo\\\) \xb7 \?5\) Tj/.test(out));     // escaped, Latin-1; what it can't show is "?"
  assert.ok(/\(Page 1 of 2\) Tj/.test(out));
});

test("text is measured and cut to fit", () => {
  assert.ok(Pdf.width("WWW", 10) > Pdf.width("iii", 10));
  const cut = Pdf.fit("A very long dashboard title that will not fit", 12, 100);
  assert.ok(cut.endsWith("...") && Pdf.width(cut, 12) <= 100);
});
