"""run(): try a widget in a notebook exactly as the widget server would."""

from __future__ import annotations

import html
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import _bao, _config
from ._errors import WidgetError
from ._scope import load_scope
from ._widget import (WidgetSpec, _fresh, discover, load_in_tree, lookup, render, spec_of, widget_files, widgets_in,
                      widgets_root)

# The modules of a widget run() or check() loads on its own (see _resolve).
RUN_PREFIX = "pgw_run"

EMBED_JS = f"https://widgets.{_config.domain()}/embed.js"


@dataclass
class Result:
    """What run() returns: the layout JSON the server would send, plus a summary."""

    json: dict
    ms: int
    lookups: dict = field(default_factory=dict)

    @property
    def blocks(self) -> list[dict]:
        return self.json["blocks"]

    @property
    def warnings(self) -> list[str]:
        return self.json["warnings"]

    def summary(self) -> str:
        parts = []
        for b in self.blocks:
            t = b["type"]
            if t == "chart":
                parts.append(f"Chart({b['kind']}, {len(b['data']['rows'])} rows)")
            elif t == "table":
                parts.append(f"Table({len(b['rows'])} rows)")
            elif t == "map":
                ds = [o["dataset"] for o in b.get("overlays") or () if o.get("server") == "curated"]
                parts.append(f"Map({len(b['points']['features'])} points, {len(b['shapes']['features'])} shapes"
                             + (f", dataset {', '.join(ds)}" if ds else "") + ")")
            elif t == "empty":
                parts.append(f"Empty({b['message']!r})")
            elif t in ("kpi", "list"):
                parts.append(f"{t.capitalize()}({len(b['items'])})")
            else:
                parts.append(t.capitalize())
        size = len(json.dumps(self.json, separators=(",", ":")))
        return f"{self.json['widget']}: {self.ms} ms · {', '.join(parts) or 'no blocks'} · {size / 1000:.1f} kB"

    def __repr__(self) -> str:
        return f"<Result {self.summary()}>"

    def html(self, height: int = 360) -> str:
        """The rendered widget as one self-contained HTML element: an iframe that loads embed.js and draws this
        result (no call to the widget server). Notebook front ends insert output HTML without running its
        scripts; an iframe's document runs them, and grows to fit what it draws. JupyterLab shows it for
        the last expression of a cell; in marimo, `mo.Html(result.html())` (or just the result)."""
        doc = self.document(gallery_tiles=True)
        # The text inside the iframe only shows where the iframe doesn't: JupyterLab drops iframes from the output
        # of a notebook it doesn't trust (one opened from a file rather than made in JupyterLab) and keeps the text.
        hint = ("The widget is drawn here once the notebook is trusted: Command palette (Ctrl+Shift+C) → "
                "Trust Notebook, then run the cell again.")
        return (f'<iframe allow="fullscreen" title="{html.escape(self.json.get("title") or self.json["widget"])}" '
                f'srcdoc="{html.escape(doc, quote=True)}" style="width:100%;border:0;height:{int(height)}px;'
                f'display:block;color-scheme:normal">{html.escape(hint)}</iframe>'
                f'<div style="font:12px monospace;opacity:.7">{html.escape(self.summary())}</div>')

    def document(self, theme: str = "auto", background: str = "transparent", gallery_tiles: bool = False) -> str:
        """A page that draws this result with embed.js (no call to the widget server for the layout).
        gallery_tiles: dataset tiles from the gallery's route, with the viewer's widgets sign-in (a notebook
        preview has no embed key)."""
        layout = self.json
        if gallery_tiles and any(o.get("server") == "curated" for o in _overlays(layout)):
            layout = json.loads(json.dumps(layout).replace("/api/v1/tiles/curated/", "/gallery-api/v1/tiles/curated/"))
        data = html.escape(json.dumps(layout), quote=True)
        return ('<!doctype html><html><head><meta charset="utf-8">'
                f'<script type="module" src="{EMBED_JS}"></script>'
                f'<style>html,body{{margin:0;background:{background}}}body{{padding:2px}}</style></head><body>'
                f'<pg-widget data-layout="{data}" theme="{html.escape(theme)}"></pg-widget>'
                '<script>new ResizeObserver(() => { const f = window.frameElement;'
                ' if (f) f.style.height = Math.ceil(document.documentElement.getBoundingClientRect().height) + "px"; })'
                '.observe(document.documentElement);</script></body></html>')

    def png(self, width: int = 720, theme: str = "light"):
        """A picture of the widget as a page draws it (light or dark), from the headless Chromium in the
        notebook image. The last line of a cell shows it; through MCP an agent gets it as an image and can
        look at what it built. Map layers from registered tile servers are drawn; Mapbox's basemap is left out."""
        from ._datasets import find
        from ._shot import png
        bg = "#ffffff" if theme == "light" else "#111418"
        names = {o["dataset"] for o in _overlays(self.json) if o.get("server") == "curated"}
        datasets = {n: find(n).describe() for n in names if find(n) is not None}
        return png(self.document(theme, bg), width=width, theme=theme, datasets=datasets)

    def _repr_html_(self) -> str:
        return self.html()


def _overlays(layout: dict) -> list[dict]:
    return [o for b in layout.get("blocks", []) if b.get("type") == "map" for o in b.get("overlays") or ()]


def _resolve(target, name: str | None) -> WidgetSpec:
    if isinstance(target, (str, Path)):
        text = str(target)
        if "::" in text and name is None:
            text, name = text.split("::", 1)
        path = Path(text).expanduser()
        if path.is_dir():
            found = discover(path)
            errors = [p for p in found.problems if not p.get("warning")]     # warnings don't stop a render
            if errors:
                raise WidgetError(f"{errors[0]['file']}: {errors[0]['error']}")
            specs = list(found.widgets.values())
        else:
            # Loaded in a package tree for its widgets/ folder (it may import its group's _helpers), after the
            # team's dataset(...)s and scope_kind(...)s: every datasets*.py and scopes*.py in that folder
            # (widgets/scopes.py, a set's own demo/scopes.py). Afresh each time: an edited helper is read again.
            root = widgets_root(path)
            _fresh(RUN_PREFIX)
            for decl in widget_files(root):
                if decl.resolve() != path.resolve() and re.fullmatch(r"(datasets|scopes)(_\w+)?\.py", decl.name):
                    load_in_tree(root, decl, RUN_PREFIX)
            specs = widgets_in(load_in_tree(root, path, RUN_PREFIX), path.resolve().relative_to(root).as_posix())
        if name:
            specs = [s for s in specs if s.name == name]
        if len(specs) != 1:
            names = ", ".join(s.name for s in specs) or "none"
            raise WidgetError(f"{target}: expected one widget, found {names} (pick one with 'file.py::name')")
        return specs[0]
    return spec_of(target)


def run(target, params: dict | None = None, *, lookups: bool = False, quiet: bool = False,
        tenant: str | None = None, **kw) -> Result:
    """Render a widget the way the widget server does and print a summary.

        run("~/projects/widgets/station_card.py", station_id="42")
        run("~/projects/widgets/stations.py::station-map")    # a file with several widgets
        run(station_card, station_id="42", lookups=True)     # also try every lookup with q=""

        run("~/projects/widgets/station_card.py", tenant="acme", station_id="42")

    Without parameters it uses each parameter's `example`. In a notebook,
    sources are read with your logins but curated and buckets only as the
    widget server can (see query()). With `tenant`, it renders as that tenant
    would see it on a page (its grants from the sandbox schema
    `entitlements`; list them with list_tenants()): scoped params checked,
    governed columns hidden, scoped values it emits checked.
    """
    spec = _resolve(target, None)
    raw = {**spec.example(), **(params or {}), **kw}
    scope = None
    if tenant is not None:
        scope = load_scope(tenant, fresh=True)
        if scope is None:
            raise WidgetError(f"no active tenant {tenant!r} (list_tenants() shows them)")
    t0 = time.monotonic()
    layout = render(spec, raw, scope=scope)
    result = Result(layout, round((time.monotonic() - t0) * 1000))
    if result.ms > spec.timeout * 1000:
        # The widget server stops a render after `timeout` seconds; here nothing does.
        layout["warnings"].append(f"took {result.ms / 1000:.1f} s here, longer than its timeout of {spec.timeout} s: "
                                  "the widget server would stop it (raise @widget(timeout=...), at most 60, or make "
                                  "it faster)")
    if lookups:
        for pname, p in spec.params.items():
            if p.lookup is not None:
                result.lookups[pname] = lookup(spec, pname, "", 5, scope=scope)
    if not quiet:
        who = _bao.identity()
        note = (f"tested as {who.name} (notebook), seeing what the widget server sees"
                if who.mode == "notebook" else f"ran as {who.name} ({who.mode})")
        print(result.summary())
        print(f"  {note}" + (f", as tenant {scope.name} ({scope.tenant})" if scope else ""))
        for w in result.warnings:
            print(f"  warning: {w}")
        for pname, rows in result.lookups.items():
            print(f"  lookup {pname}: {len(rows)} values, e.g. {rows[:2]}")
    return result
