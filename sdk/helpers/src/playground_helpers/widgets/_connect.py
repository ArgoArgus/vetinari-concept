"""How widgets connect: checks across every widget of a revision, so they work together in dashboards and
with follow=.

Widgets connect by parameter names. A widget's clicks emit {name: value} (`emits=`); a widget that takes a
parameter of that name follows it; a dashboard filter sets the parameters bound to it. So a name is a
contract: the same name means the same thing (type, scope kind) everywhere, what is emitted is something a
widget takes, and an id a widget needs can come from somewhere (a widget that emits it, or a lookup).

`connection_problems()` lists what breaks that, as warnings (discovery adds them to the revision's problems;
the gallery shows them under "To tidy", and check() for the widget it checks).
"""

from __future__ import annotations

import difflib


def _picks_data(p: dict) -> bool:
    return p["type"] == "uuid" or p["name"] == "id" or p["name"].endswith("_id")


def connection_problems(widgets: dict[str, dict]) -> list[dict]:
    """Warnings about how the widgets (name -> describe()) connect: [{"widget", "file", "error", "warning"}]."""
    out: list[dict] = []
    takes: dict[str, list[tuple[str, dict]]] = {}      # param name -> [(widget, param)]
    emitted_by: dict[str, list[str]] = {}
    for n, w in widgets.items():
        for p in w.get("params") or []:
            takes.setdefault(p["name"], []).append((n, p))
        for e in w.get("emits") or []:
            emitted_by.setdefault(e, []).append(n)

    def warn(n: str, message: str) -> None:
        out.append({"widget": n, "file": widgets[n].get("module", ""), "error": f"{n}: {message}", "warning": True})

    for n, w in sorted(widgets.items()):
        own = {p["name"] for p in w.get("params") or []}
        # What it emits: some other widget should take it, by exactly that name.
        for e in w.get("emits") or []:
            if not any(m != n for m, _ in takes.get(e, [])):
                like = difflib.get_close_matches(e, [k for k in takes if k not in own], n=1, cutoff=0.6)
                warn(n, f"emits {e!r}, but no widget takes {e!r}, so nothing can follow it"
                        + (f" (did you mean {like[0]!r}, which {takes[like[0]][0][0]} takes?)" if like else
                           " (emit the name the widgets that should follow it take)"))
        # The ids it needs: something should be able to give them.
        for p in w.get("params") or []:
            if _picks_data(p) and not p.get("has_lookup") and not p.get("choices") and \
                    not any(m != n for m in emitted_by.get(p["name"], [])):
                warn(n, f"takes {p['name']!r}, but no widget emits it and it has no lookup: in a dashboard it can "
                        "only be a fixed value (add lookup=, or emit it from the widget people pick it in)")
        # Its kind and what it does.
        if w.get("kind") == "picker" and not w.get("emits"):
            warn(n, "is a picker but emits nothing (emits=[...] and emit= on the block people click)")
        if w.get("kind") == "detail" and not any(_picks_data(p) for p in w.get("params") or []):
            warn(n, "is a detail widget but takes no id (a detail shows one thing, by its id: station_id, ...)")

    # One name, one meaning: the same type and scope kind wherever it's used.
    for name, uses in sorted(takes.items()):
        if len(uses) < 2:
            continue
        for what, key in (("type", "type"), ("scope kind", "scope")):
            seen = {}
            for n, p in uses:
                seen.setdefault(p.get(key) or "(none)", []).append(n)
            if len(seen) > 1:
                first = sorted(seen.items())
                warn(first[0][1][0], f"the parameter {name!r} has a different {what} in different widgets ("
                     + "; ".join(f"{v}: {', '.join(ns)}" for v, ns in first)
                     + "): one name should mean one thing, or a filter or selection can't feed them all")
    return out
