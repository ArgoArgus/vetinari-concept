/** A small, safe markdown subset: paragraphs, - lists, **bold**, *italic*, `code`, [text](https://...). Text
 *  only ever becomes text nodes; links are https only. */

import {el} from "./dom";

function inline(text: string): (Node | string)[] {
  const out: (Node | string)[] = [];
  const re = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\))/g;
  let last = 0, m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    if (t.startsWith("**")) out.push(el("strong", {text: t.slice(2, -2)}));
    else if (t.startsWith("`")) out.push(el("code", {text: t.slice(1, -1)}));
    else if (t.startsWith("[")) {
      const [, label, href] = t.match(/^\[([^\]]+)\]\(([^)\s]+)\)$/) as RegExpMatchArray;
      out.push(/^https:\/\//.test(href) ? el("a", {href, target: "_blank", rel: "noopener noreferrer", text: label})
                                        : label);
    } else out.push(el("em", {text: t.slice(1, -1)}));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function markdown(md: unknown): DocumentFragment {
  const frag = document.createDocumentFragment();
  for (const para of String(md || "").split(/\n\s*\n/)) {
    const lines = para.split("\n").filter((l) => l.trim());
    if (!lines.length) continue;
    if (lines.every((l) => /^\s*[-*] /.test(l))) {
      frag.append(el("ul", {}, lines.map((l) => el("li", {}, inline(l.replace(/^\s*[-*] /, ""))))));
    } else frag.append(el("p", {}, inline(lines.join(" "))));
  }
  return frag;
}
