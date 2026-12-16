/** A carousel of images: arrows, swipe and the keyboard move through them; thumbnails below; a click on the image
 *  selects it (its params). Only https images; a broken one says so instead of showing nothing. */

import type {BlockCtx, CarouselBlock} from "../types";
import {el} from "../dom";

function chevron(d: string): SVGSVGElement {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("fill", "none"); svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "2.5"); svg.setAttribute("stroke-linecap", "round");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", d); svg.append(path);
  return svg;
}

export function carousel(b: CarouselBlock, ctx: BlockCtx): HTMLElement {
  const items = (b.items || []).filter((i) => /^https:\/\//.test(i.src || ""));
  if (!items.length) return el("div", {class: "s", text: "No images."});
  const img = el("img", {referrerpolicy: "no-referrer", decoding: "async", draggable: "false"});
  const broken = el("div", {class: "broken", hidden: ""}, "This image couldn't be loaded.");
  const count = el("div", {class: "count"});
  const stage = el("div", {class: "stage", tabindex: "0", role: "region", "aria-roledescription": "carousel",
    "aria-label": b.title || "Images", style: `height:${b.height || 320}px;--fit:${b.fit === "contain" ? "contain" : "cover"}`},
  img, broken);
  const cap = el("div", {class: "cap"});
  let at = 0;
  const thumbs = items.length > 1 ? el("div", {class: "thumbs"}, items.map((i, n) =>
    el("button", {type: "button", title: i.caption || `Image ${n + 1}`, "aria-label": `Show image ${n + 1}`, onclick: () => show(n)},
      el("img", {src: i.src, alt: "", loading: "lazy", decoding: "async", referrerpolicy: "no-referrer",
        onerror: (e: Event) => (e.target as HTMLElement).classList.add("gone")})))) : null;
  const show = (n: number) => {
    at = (n + items.length) % items.length;
    const i = items[at];
    broken.hidden = true;
    img.classList.add("loading");
    img.alt = i.caption || `Image ${at + 1} of ${items.length}`;
    img.src = i.src;
    count.textContent = `${at + 1} / ${items.length}`;
    cap.replaceChildren(el("span", {text: i.caption ?? ""}),
      el("a", {href: i.src, target: "_blank", rel: "noopener noreferrer", text: "Full size ↗"}));
    if (thumbs) [...thumbs.children].forEach((t, k) => {
      t.classList.toggle("on", k === at);
      if (k === at) {   // keep it in view by scrolling the strip only, never the host page
        const strip = thumbs, left = (t as HTMLElement).offsetLeft;   // the strip is the offsetParent
        if (left < strip.scrollLeft) strip.scrollLeft = left;
        else if (left + (t as HTMLElement).offsetWidth > strip.scrollLeft + strip.clientWidth)
          strip.scrollLeft = left + (t as HTMLElement).offsetWidth - strip.clientWidth;
      }
    });
    for (const k of [at + 1, at - 1]) {   // warm the neighbours
      const next = items[(k + items.length) % items.length];
      if (next && next !== i) Object.assign(new Image(), {referrerPolicy: "no-referrer", src: next.src});
    }
  };
  const current = () => img.getAttribute("src") === items[at].src;
  img.addEventListener("load", () => { if (current()) { img.classList.remove("loading"); broken.hidden = true; } });
  img.addEventListener("error", () => { if (current()) { img.classList.remove("loading"); broken.hidden = false; } });
  let swiped = false;
  img.addEventListener("click", () => { if (!swiped) ctx.select(b, items[at], at, items[at].params); });
  if (items.length > 1) {
    stage.append(
      el("button", {type: "button", class: "nav prev", "aria-label": "Previous image", onclick: () => show(at - 1)},
        chevron("M15 6l-6 6 6 6")),
      el("button", {type: "button", class: "nav next", "aria-label": "Next image", onclick: () => show(at + 1)},
        chevron("M9 6l6 6-6 6")),
      count);
    stage.addEventListener("keydown", (e) => {
      if (e.key === "ArrowLeft") { show(at - 1); e.preventDefault(); }
      if (e.key === "ArrowRight") { show(at + 1); e.preventDefault(); }
    });
    let x0: number | null = null;
    stage.addEventListener("pointerdown", (e) => { x0 = e.clientX; swiped = false; });
    stage.addEventListener("pointerup", (e) => {
      if (x0 !== null && Math.abs(e.clientX - x0) > 40) { swiped = true; show(at + (e.clientX < x0 ? 1 : -1)); }
      x0 = null;
    });
  }
  show(0);
  return el("div", {class: "carousel"}, stage, cap, thumbs);
}
