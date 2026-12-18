"""The layout format's names and limits (the format: this package's docstring), and walking a layout's items."""

from __future__ import annotations

import re

GRID = 48
DEVICES = ("desktop", "tablet", "phone")
AUDIENCES = ("tenant", "internal")
KINDS = ("widget", "filters")
MODES = ("overlay", "push")
NAME = re.compile(r"^[a-z][a-z0-9-]{1,62}$")
ID = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
# Attributes a placed widget may set (embed.js's host attributes that make sense per item).
ITEM_ATTRS = {"fill", "frameless", "header", "map-controls", "empty", "errors", "theme", "actions"}
# actions="view save": a widget's own buttons (view it larger, save it as a PNG)
ACTIONS = {"view", "save"}


def sources(v) -> list:
    """`from` as a list (one item id, or several)."""
    return v if isinstance(v, list) else [v]


def _items(layout: dict):
    """Every item of a device layout, with where it is: ("canvas", item), ("top", item), ("right/<state>", item)."""
    for it in layout.get("canvas") or []:
        yield "canvas", it
    for it in ((layout.get("top") or {}).get("items") or []) if isinstance(layout.get("top"), dict) else []:
        yield "top", it
    for side in ("left", "right"):
        for st in ((layout.get(side) or {}).get("states") or []):
            for it in st.get("items") or []:
                yield f"{side}/{st.get('id', '?')}", it


def widgets_used(d: dict) -> set[str]:
    return {it["widget"] for lay in (d.get("layouts") or {}).values() if isinstance(lay, dict)
            for _, it in _items(lay) if isinstance(it, dict) and it.get("widget")}


def blank(title: str, audience: str) -> dict:
    return {"title": title, "description": "", "audience": audience, "filters": [],
            "layouts": {"desktop": {"canvas": []}, "tablet": {"derived_from": "desktop"},
                        "phone": {"derived_from": "desktop"}}}
