/** A small, safe markdown subset: paragraphs, - lists, **bold**, *italic*, `code`, [text](https://...). Text
 *  only ever becomes text nodes; links are https only. parse() reads it (pure: the tests use it); markdown()
 *  makes the nodes. */

import {el} from "./dom";

export type Inline = { kind: "text" | "strong" | "em" | "code"; text: string } | { kind: "link"; text: string; href: string };
export type MdBlock = { kind: "p"; inline: Inline[] } | { kind: "ul"; items: Inline[][] };

export function inline(text: string): Inline[] {
  const out: Inline[] = [];
  const re = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\))/g;
  let last = 0, m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push({kind: "text", text: text.slice(last, m.index)});
    const t = m[0];
    if (t.startsWith("**")) out.push({kind: "strong", text: t.slice(2, -2)});
    else if (t.startsWith("`")) out.push({kind: "code", text: t.slice(1, -1)});
    else if (t.startsWith("[")) {
      const [, label, href] = t.match(/^\[([^\]]+)\]\(([^)\s]+)\)$/) as RegExpMatchArray;
      out.push(/^https:\/\//.test(href) ? {kind: "link", text: label, href} : {kind: "text", text: label});
    } else out.push({kind: "em", text: t.slice(1, -1)});
    last = m.index + t.length;
  }
  if (last < text.length) out.push({kind: "text", text: text.slice(last)});
  return out;
}

export function parse(md: unknown): MdBlock[] {
  const out: MdBlock[] = [];
  for (const para of String(md || "").split(/\n\s*\n/)) {
    const lines = para.split("\n").filter((l) => l.trim());
    if (!lines.length) continue;
    if (lines.every((l) => /^\s*[-*] /.test(l))) out.push({kind: "ul", items: lines.map((l) => inline(l.replace(/^\s*[-*] /, "")))});
    else out.push({kind: "p", inline: inline(lines.join(" "))});
  }
  return out;
}

const node = (i: Inline): Node | string =>
  i.kind === "text" ? i.text
    : i.kind === "link" ? el("a", {href: i.href, target: "_blank", rel: "noopener noreferrer", text: i.text})
    : el(i.kind, {text: i.text});

export function markdown(md: unknown): DocumentFragment {
  const frag = document.createDocumentFragment();
  for (const b of parse(md))
    frag.append(b.kind === "ul" ? el("ul", {}, b.items.map((li) => el("li", {}, li.map(node)))) : el("p", {}, b.inline.map(node)));
  return frag;
}
