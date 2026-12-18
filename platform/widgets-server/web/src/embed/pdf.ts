/** A small PDF writer: pages of JPEG images, text in the standard Helvetica fonts and filled rectangles. Enough for
 *  a dashboard's export (embed/dashboard/export.ts) without a library: coordinates in points from the page's top
 *  left, colours as "#rrggbb". */

export type Rgb = string;

interface Page { w: number; h: number; ops: string[]; images: number[] }
interface Image { bytes: Uint8Array; w: number; h: number }

/** Text in WinAnsi (Latin-1 and a few more): what the standard fonts can show; anything else becomes "?". */
function latin(s: string): string {
  return s.replace(/[–—]/g, "-").replace(/[‘’]/g, "'").replace(/[“”]/g, '"')
    .replace(/…/g, "...").replace(/[^\x20-\x7e\xa0-\xff]/g, "?");
}
const esc = (s: string) => latin(s).replace(/[\\()]/g, (c) => `\\${c}`);
const num = (n: number) => (Math.round(n * 100) / 100).toString();
const rgb = (c: Rgb) => {
  const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(c) || ["", "00", "00", "00"];
  return [m[1], m[2], m[3]].map((x) => num(parseInt(x, 16) / 255)).join(" ");
};
const bytes = (s: string) => Uint8Array.from(s, (c) => c.charCodeAt(0) & 255);

/** Helvetica's widths (thousandths of the size) for the ASCII range, to measure and cut text. */
const W = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
  556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556,
  833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500,
  556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500,
  334, 260, 334, 584];

export class Pdf {
  private pages: Page[] = [];
  private images: Image[] = [];

  /** A new page (points; A4 landscape is 842 x 595); what follows draws on it. */
  page(w: number, h: number): this { this.pages.push({w, h, ops: [], images: []}); this.at = this.pages.length - 1; return this; }
  /** Draw on page i (0-based) again: footers that need the page count. */
  goto(i: number): this { this.at = i; return this; }
  get count(): number { return this.pages.length; }
  private at = 0;
  private get cur(): Page { return this.pages[this.at]; }

  rect(x: number, y: number, w: number, h: number, fill: Rgb): this {
    this.cur.ops.push(`${rgb(fill)} rg ${num(x)} ${num(this.cur.h - y - h)} ${num(w)} ${num(h)} re f`);
    return this;
  }

  /** Text with its baseline at y. */
  text(s: string, x: number, y: number, size: number, color: Rgb, bold = false): this {
    this.cur.ops.push(`BT /${bold ? "F2" : "F1"} ${num(size)} Tf ${rgb(color)} rg ${num(x)} ${num(this.cur.h - y)} Td (${esc(s)}) Tj ET`);
    return this;
  }

  /** A text's width in points (bold is about 6% wider). */
  static width(s: string, size: number, bold = false): number {
    let t = 0;
    for (const c of latin(s)) { const k = c.charCodeAt(0) - 32; t += k >= 0 && k < W.length ? W[k] : 556; }
    return (t / 1000) * size * (bold ? 1.06 : 1);
  }

  /** The text, cut with "..." to fit `max` points. */
  static fit(s: string, size: number, max: number, bold = false): string {
    if (Pdf.width(s, size, bold) <= max) return s;
    let t = s;
    while (t.length > 1 && Pdf.width(`${t}...`, size, bold) > max) t = t.slice(0, -1);
    return `${t.trimEnd()}...`;
  }

  /** A JPEG (its bytes and pixel size) drawn into the box x, y, w, h. */
  jpeg(img: Image, x: number, y: number, w: number, h: number): this {
    const i = this.images.push(img) - 1;
    this.cur.images.push(i);
    this.cur.ops.push(`q ${num(w)} 0 0 ${num(h)} ${num(x)} ${num(this.cur.h - y - h)} cm /Im${i} Do Q`);
    return this;
  }

  /** The PDF file. */
  bytes(): Uint8Array {
    const parts: Uint8Array[] = [];
    const offsets: number[] = [];
    let at = 0;
    const put = (b: Uint8Array | string) => { const u = typeof b === "string" ? bytes(b) : b; parts.push(u); at += u.length; };
    // objects: 1 catalog, 2 pages, 3-4 fonts, then the images, then a page and its content per page
    const imgBase = 5, pageBase = imgBase + this.images.length;
    const obj = (n: number, body: () => void) => { offsets[n] = at; put(`${n} 0 obj\n`); body(); put("\nendobj\n"); };
    put("%PDF-1.4\n%\xe2\xe3\xcf\xd3\n");
    obj(1, () => put("<< /Type /Catalog /Pages 2 0 R >>"));
    obj(2, () => put(`<< /Type /Pages /Count ${this.pages.length} /Kids [${this.pages.map((_, i) => `${pageBase + 2 * i} 0 R`).join(" ")}] >>`));
    obj(3, () => put("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"));
    obj(4, () => put("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"));
    this.images.forEach((im, i) => obj(imgBase + i, () => {
      put(`<< /Type /XObject /Subtype /Image /Width ${im.w} /Height ${im.h} /ColorSpace /DeviceRGB /BitsPerComponent 8 ` +
        `/Filter /DCTDecode /Length ${im.bytes.length} >>\nstream\n`);
      put(im.bytes); put("\nendstream");
    }));
    this.pages.forEach((p, i) => {
      const n = pageBase + 2 * i;
      const xo = p.images.map((k) => `/Im${k} ${imgBase + k} 0 R`).join(" ");
      obj(n, () => put(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${num(p.w)} ${num(p.h)}] ` +
        `/Resources << /Font << /F1 3 0 R /F2 4 0 R >> /XObject << ${xo} >> >> /Contents ${n + 1} 0 R >>`));
      const content = bytes(p.ops.join("\n"));
      obj(n + 1, () => { put(`<< /Length ${content.length} >>\nstream\n`); put(content); put("\nendstream"); });
    });
    const xref = at, count = pageBase + 2 * this.pages.length;
    put(`xref\n0 ${count}\n0000000000 65535 f \n`);
    for (let n = 1; n < count; n++) put(`${String(offsets[n]).padStart(10, "0")} 00000 n \n`);
    put(`trailer\n<< /Size ${count} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
    const out = new Uint8Array(at);
    let o = 0;
    for (const p of parts) { out.set(p, o); o += p.length; }
    return out;
  }
}

/** A canvas as a JPEG for the PDF (its bytes and pixel size). */
export async function jpegOf(c: HTMLCanvasElement, quality = 0.9): Promise<Image> {
  const blob = await new Promise<Blob>((ok, fail) => c.toBlob((b) => (b ? ok(b) : fail(new Error("no JPEG"))), "image/jpeg", quality));
  return {bytes: new Uint8Array(await blob.arrayBuffer()), w: c.width, h: c.height};
}
