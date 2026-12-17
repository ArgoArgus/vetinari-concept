// The gallery's shared look and DOM helpers (Tailwind, styles/app.css): the builder and the gallery pages
// import them (each bundles its own copy). Class strings live here as literals so Tailwind finds them.

// --- the look: class strings for the controls that repeat ---------------------------------------------
export const INK = "text-on-surface-strong dark:text-on-surface-dark-strong";
export const MUTED = "text-on-surface dark:text-on-surface-dark";
export const LINE = "border-outline dark:border-outline-dark";
export const BTN = `inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-radius border px-3 py-1.5 text-sm font-medium
  transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cprimary
  disabled:cursor-not-allowed disabled:opacity-50`;
export const C = {
  ink: INK, muted: MUTED, line: LINE,
  btn: `${BTN} ${LINE} bg-surface ${INK} hover:border-cprimary dark:bg-surface-dark`,
  primary: `${BTN} border-cprimary bg-cprimary text-on-cprimary hover:brightness-110`,
  ghost: `${BTN} border-transparent bg-transparent ${MUTED} hover:bg-black/5 hover:text-on-surface-strong dark:hover:bg-white/10 dark:hover:text-on-surface-dark-strong`,
  danger: `${BTN} ${LINE} bg-transparent text-danger hover:border-danger`,
  small: "px-2 py-1 text-xs",
  icon: `inline-grid size-6 shrink-0 place-items-center rounded-radius border border-transparent text-xs leading-none ${MUTED} hover:bg-black/5 hover:text-danger dark:hover:bg-white/10`,
  input: `w-full min-w-0 rounded-radius border ${LINE} bg-surface px-2.5 py-1.5 text-sm ${INK} dark:bg-surface-dark
    focus:outline-2 focus:-outline-offset-1 focus:outline-cprimary disabled:opacity-60`,
  // the same without a width, for a field that sizes to its content or a flex row (two width utilities on one
  // element don't combine: the generated CSS's order decides, not the class order)
  field: `min-w-0 rounded-radius border ${LINE} bg-surface px-2.5 py-1.5 text-sm ${INK} dark:bg-surface-dark
    focus:outline-2 focus:-outline-offset-1 focus:outline-cprimary disabled:opacity-60`,
  label: `grid min-w-0 gap-1 text-xs ${MUTED}`,
  check: `inline-flex items-center gap-1.5 text-xs ${INK}`,
  h2: `text-base font-bold ${INK}`,
  section: `mb-2 mt-6 text-[11px] font-semibold uppercase tracking-wider ${MUTED}`,
  note: `text-xs leading-relaxed ${MUTED}`,
  card: `relative rounded-radius border ${LINE} p-3`,
  err: "text-sm text-danger",
  code: `rounded bg-surface-alt px-1.5 py-0.5 font-mono text-[11px] ${MUTED} dark:bg-surface-dark`,
  seg: `inline-flex shrink-0 overflow-hidden rounded-radius border ${LINE}`,
  // Hover: a tint that shows in either theme (surface-alt is near white on a white bar; the dark page is
  // surface-dark itself), the text brightens;
  // the chosen one keeps its colour and only lightens (a hover grey replaced it).
  segBtn: `px-3 py-1.5 text-sm ${MUTED} transition-colors hover:bg-black/5 hover:text-on-surface-strong
    dark:hover:bg-white/10 dark:hover:text-on-surface-dark-strong aria-pressed:bg-cprimary aria-pressed:text-on-cprimary
    aria-pressed:hover:bg-cprimary aria-pressed:hover:text-on-cprimary aria-pressed:hover:brightness-110
    dark:aria-pressed:hover:bg-cprimary dark:aria-pressed:hover:text-on-cprimary`,
};
export const pill = (kind?: "ok" | "warn" | "bad" | ""): string => `inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-xs font-medium ${
  kind === "ok" ? "bg-success/15 text-success" : kind === "warn" ? "bg-cdeepOrange/15 text-cdeepOrange"
  : kind === "bad" ? "bg-danger/15 text-danger"
  : `bg-surface-alt ring-1 ring-inset ring-outline ${MUTED} dark:bg-surface-dark dark:ring-outline-dark`}`;

/** What an event handler gets: the event, with its target and currentTarget as the form control they are in
 *  practice (the DOM types them as plain EventTarget, which helps nobody in a handler). */
export type Ev = Event & PointerEvent & KeyboardEvent & {
  target: HTMLInputElement & HTMLElement;
  currentTarget: HTMLInputElement & HTMLButtonElement & HTMLElement;
};
/** Attributes: class, text, on<event> handlers, value, checked; null, undefined and false are left out. */
export type Attrs = { [handler: `on${string}`]: ((e: Ev) => unknown) | null | undefined } & { [attr: string]: unknown };
export type Kid = Node | string | number | null | undefined | false | Kid[];

/** An element: attrs (class, text, on<event>, value, checked; null/false left out) and children. */
export function h<K extends keyof HTMLElementTagNameMap>(tag: K, attrs?: Attrs, ...kids: Kid[]): HTMLElementTagNameMap[K];
export function h(tag: string, attrs?: Attrs, ...kids: Kid[]): HTMLElement;
export function h(tag: string, attrs: Attrs = {}, ...kids: Kid[]): HTMLElement {
  const n = document.createElement(tag) as HTMLElement & { value?: unknown; checked?: boolean };
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") n.textContent = String(v); else if (k === "class") n.className = String(v).replace(/\s+/g, " ").trim();
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v as EventListener);
    else if (k === "value") n.value = v; else if (k === "checked") n.checked = !!v;
    else n.setAttribute(k, v === true ? "" : String(v));
  }
  for (const c of (kids as unknown[]).flat(Infinity))
    if (c !== null && c !== undefined && c !== false) n.append(c instanceof Node ? c : String(c));
  return n;
}
export const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x));
// replaceChildren writes null as the text "null": leave out the parts a page doesn't have.
export const fill = (el: Element, ...kids: Kid[]): void =>
  el.replaceChildren(...(kids as unknown[]).flat(Infinity).filter((k): k is Node | string => k !== null && k !== undefined && k !== false)
    .map((k) => (typeof k === "number" ? String(k) : k as Node | string)));
export const asList = <T>(v: T | T[] | null | undefined): T[] => (Array.isArray(v) ? v : v === null || v === undefined ? [] : [v]);
export const input = (attrs: Attrs = {}): HTMLInputElement => h("input", {class: C.input, ...attrs});
export const select = (attrs: Attrs = {}, ...options: Kid[]): HTMLSelectElement => h("select", {class: C.input, ...attrs}, ...options);
export const option = (value: unknown, text: unknown, selected = false, disabled = false): HTMLOptionElement =>
  h("option", {value, text, selected, disabled});
export const field = (label: string, control: Kid): HTMLLabelElement => h("label", {class: C.label}, h("span", {text: label}), control);

/** Under a paged list: "‹ Previous · 10–18 of 26 · Next ›"; nothing when it all fits on one page. */
export function pager(total: number, size: number, page: number, go: (page: number) => void): HTMLElement | null {
  const pages = Math.ceil(total / size);
  if (pages <= 1) return null;
  const btn = (text: string, to: number, off: boolean) => h("button", {type: "button", class: `${C.btn} ${C.small}`, text,
    disabled: off ? "" : null, onclick: () => go(to)});
  return h("nav", {class: "mt-3 flex items-center justify-center gap-3 text-xs", "aria-label": "Pages"},
    btn("‹ Previous", page - 1, page === 0),
    h("span", {class: MUTED, text: `${page * size + 1}–${Math.min(total, (page + 1) * size)} of ${total}`}),
    btn("Next ›", page + 1, page >= pages - 1));
}
