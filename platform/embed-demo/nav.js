// The demo site's shell: top bar, sidebar of demos, and a "How this page is
// wired" panel generated from the page's own <pg-widget> elements (so it is
// always what the page really does). Nothing here is needed to embed widgets.
(() => {
  const DEMOS = [
    ["Start here", [["/", "How it fits together"]]],
    ["Demos", [
      ["/outlets.html", "Outlets: Martin tiles", "map → photos, indices, profile, traffic"],
      ["/areas.html", "Areas: composed widgets", "select → categories → products"],
      ["/react.html", "React", "the same, from React state"],
    ]],
    ["Tenants", [
      ["/tenants.html", "Tenants: scoped to each", "tokens → entitlements → data"],
      ["/report.html", "Report for a customer", "an issued token, no backend"],
    ]],
    ["Use it", [
      ["/docs.html", "Integration docs"],
      ["https://widgets.playground.localhost/", "Widget gallery ↗", "signed in"],
      ["https://widgets.playground.localhost/docs", "Writing widgets ↗", "signed in"],
    ]],
  ];
  const here = location.pathname === "/index.html" ? "/" : location.pathname;
  const h = (tag, attrs = {}, ...kids) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) n.setAttribute(k, v);
    n.append(...kids.flat().filter((k) => k !== null && k !== undefined));
    return n;
  };
  const store = {get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } },
                 set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } }};

  // Look: the host page's own theme and tokens (widgets follow them).
  const tokens = store.get("demo-tokens") ?? "tokens-mapping";
  if (tokens) document.body.classList.add(tokens);
  // The page says which mode it is in, both ways: widgets on theme="auto" follow it (not the OS setting).
  document.documentElement.classList.add(store.get("demo-dark") === "1" ? "dark" : "light");

  const style = h("select", {"aria-label": "Host style"},
    h("option", {value: "tokens-mapping"}, "mapping-demo style"), h("option", {value: "tokens-frontend"}, "frontend style"),
    h("option", {value: ""}, "widget defaults"));
  style.value = tokens;
  style.addEventListener("change", () => {
    document.body.classList.remove("tokens-mapping", "tokens-frontend");
    if (style.value) document.body.classList.add(style.value);
    store.set("demo-tokens", style.value);
  });
  const dark = h("button", {type: "button"}, "Dark");
  dark.addEventListener("click", () => {
    const on = document.documentElement.classList.toggle("dark");
    document.documentElement.classList.toggle("light", !on);
    store.set("demo-dark", on ? "1" : "0");
  });
  // Who the page shows widgets for: a tenant (tenant.js; switch it here).
  let who = null;
  if (window.demoTenant) {
    const pick = h("select", {"aria-label": "Signed in as"}, h("option", {value: window.demoTenant.id}, window.demoTenant.id));
    window.demoTenant.tenants.then((list) => {
      const opt = (t) => h("option", {value: t.tenant}, `${t.name} (${t.countries.join(", ") || "?"}, ${t.provider === "m360" ? "M360 SIT" : "ours"})`);
      const picks = list.filter((t) => t.demo), rest = list.filter((t) => !t.demo);
      pick.replaceChildren(h("optgroup", {label: "Demo picks"}, ...picks.map(opt)),
        h("optgroup", {label: `All current tenants (${rest.length} more)`}, ...rest.map(opt)));
      pick.value = window.demoTenant.id;
    });
    pick.addEventListener("change", () => window.demoTenant.signIn(pick.value));
    document.addEventListener("demo:tenant", (e) => { pick.value = e.detail.tenant; });
    who = h("label", {class: "signin"}, h("span", {}, "Signed in as"), pick);
  }
  document.body.prepend(h("header", {}, h("span", {class: "mark", "aria-hidden": "true"}, "OC"), h("b", {}, "Outlet console"),
    h("span", {class: "pill"}, "Demo app · embeds playground widgets"), h("div", {class: "right"}, who, style, dark)));

  const demos = DEMOS[1][1];
  const n = demos.findIndex(([href]) => href === here);
  const h1 = document.querySelector("main h1");
  if (h1 && n >= 0) h1.before(h("div", {class: "eyebrow"}, `Demo ${n + 1} of ${demos.length}`));
  const nav = document.getElementById("nav");
  if (nav) {
    nav.append(...DEMOS.map(([group, links]) => h("div", {class: "group"}, h("div", {class: "label"}, group),
      ...links.map(([href, text, sub]) => h("a", {href, "aria-current": href === here ? "page" : null,
        target: href.startsWith("http") ? "_blank" : null}, text, sub ? h("small", {}, sub) : null)))),
      h("div", {class: "flow", title: "How it fits together"},
        h("div", {class: "label"}, "How it fits together"),
        ...["Sources, curated, Martin", "widget (Python in widgets/)", "widget server: key + origin", "embed.js in this page"]
          .flatMap((t, i) => [i ? h("span", {class: "arrow"}, "↓") : null, h("span", {class: "box"}, t)])));
  }

  // "How this page is wired": the embed line and every widget as it is in the DOM
  // now, the page's glue code (the <script data-glue> elements: the code that
  // actually runs), and a log of what changed on the widgets, and why.
  const wired = document.getElementById("wired");
  if (wired) {
    wired.open = true;
    const markup = h("code"), changes = h("ol", {class: "changes"});
    const glueScripts = [...document.querySelectorAll("script[data-glue]")];
    const noGlue = document.body.dataset.glue === "none";
    const describe = (w) => w.id ? `#${w.id}` : w.getAttribute("name");
    const render = () => {
      const script = document.querySelector('script[src*="embed.js"]');
      const lines = [`<script type="module" src="${script ? script.getAttribute("src") : "…/embed.js?key=…"}"></script>`, ""];
      for (const w of document.querySelectorAll("pg-widget")) {
        const attrs = [...w.attributes].filter((a) => !["class", "style"].includes(a.name))
          .map((a) => (a.value === "" ? a.name : `${a.name}="${a.value.length > 60 ? a.value.slice(0, 57) + "…" : a.value}"`));
        lines.push(`<pg-widget ${attrs.join(" ")}></pg-widget>`);
      }
      markup.textContent = lines.join("\n");
    };
    const glueBlock = noGlue
      ? h("div", {class: "noglue"}, h("b", {}, "No script. "), "The widgets' ", h("code", {}, "follow"),
          " attributes do the wiring: each takes the parameters the widgets it follows emit when you click.")
      : h("div", {}, ...glueScripts.map((g) => h("div", {class: "glue"},
          h("div", {class: "glue-title"}, g.dataset.glue || "Glue"),
          h("pre", {}, h("code", {}, g.textContent.replace(/^\n+|\s+$/g, "").replace(/^ {2}/gm, ""))))));
    const toast = h("div", {class: "toast", role: "status", hidden: ""});
    document.body.append(toast);
    let toastTimer;
    const note = (w, attr, value, cause) => {
      const v = value === null ? "removed" : value.length > 46 ? value.slice(0, 43) + "…" : value;
      const item = h("li", {}, h("span", {class: `cause ${cause.startsWith("follow") ? "follow" : "script"}`}, cause), " ",
        h("code", {}, describe(w)), " ", h("b", {}, attr), " → ", h("code", {}, v));
      changes.prepend(item);
      while (changes.children.length > 8) changes.lastChild.remove();
      toast.replaceChildren(h("b", {}, cause.startsWith("follow") ? "follow" : "page script"), ` set ${attr} on ${describe(w)}`);
      toast.hidden = false;
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => { toast.hidden = true; }, 3500);
    };
    wired.append(h("summary", {}, "How this page is wired"),
      h("div", {class: "cols"},
        h("div", {}, h("div", {class: "part"}, "1 · Markup (live: the widgets' attributes right now)"), h("pre", {}, markup)),
        h("div", {}, h("div", {class: "part"}, noGlue ? "2 · Glue" : "2 · Glue (the script that runs on this page)"), glueBlock)),
      h("div", {class: "part"}, "3 · What just changed (click around)"), changes);
    render();
    // Who changed an attribute: embed.js announces follow (pg-widget:follow) just
    // before applying it; any other change on a widget is the page's own script.
    const following = new Map();
    document.addEventListener("pg-widget:follow", (e) => {
      following.set(e.target, `follow ${e.detail.from}`);
      setTimeout(() => following.delete(e.target), 50);
    });
    new MutationObserver((records) => {
      let changed = false;
      for (const r of records) {
        if (wired.contains(r.target) || toast.contains(r.target)) continue;
        if (r.type === "attributes" && r.target.localName === "pg-widget" && !["class", "style"].includes(r.attributeName)) {
          const value = r.target.getAttribute(r.attributeName);
          if (value !== r.oldValue) note(r.target, r.attributeName, value, following.get(r.target) || "page script");
          changed = true;
        } else if (r.type === "childList" && [...r.addedNodes, ...r.removedNodes].some((n) => n.nodeType === 1 &&
            (n.localName === "pg-widget" || n.querySelector?.("pg-widget")))) changed = true;
      }
      if (changed) render();
    }).observe(document.body, {subtree: true, attributes: true, attributeOldValue: true, childList: true});
  }
})();
