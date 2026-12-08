"""Embeddable widgets: a Python function that reads data and returns built-in
blocks; the widget server hosts it and any web page shows it with

    <script type="module" src="https://widgets.playground.localhost/embed.js?key=..."></script>
    <pg-widget name="outlet-card" location-id="019e725e-..."></pg-widget>

A widget lives in widgets/<file>.py of the projects repository:

    from playground_helpers.widgets import widget, Param, query, Kpi, Map

    def outlets(q, limit):
        return query("warehouse", "select id::text, name from warehouse.locations where name ilike %(q)s "
                     "order by name limit %(n)s", q=f"%{q}%", n=limit)

    @widget(title="Outlet card", params={"location_id": Param(str, example="019e725e-6607-70c7-b94e-0199184c269b",
                                                              lookup=outlets)})
    def outlet_card(location_id: str):
        o = query("warehouse", "select l.name, g.admin_1, g.lat, g.lon from warehouse.locations l "
                  "join warehouse.location_geometry g on g.location_id = l.id where l.id = %(id)s::uuid",
                  id=location_id)
        return [Kpi(o, value="name", caption="admin_1"), Map(o)]

Try it in a notebook before you open a pull request:

    from playground_helpers.widgets import run
    run("~/projects/widgets/outlet_card.py", location_id="019e725e-...", lookups=True)
"""

from ._blocks import Block, Carousel, Chart, Empty, Items, Kpi, Layout, List, Map, Table, Text, Tiles
from ._datasets import Dataset, dataset
from ._errors import ParamError, SourceUnavailable, WidgetDataTooLarge, WidgetError
from ._params import UUID, Param
from ._query import available, query
from ._run import Result, run
from ._scope import NotInScope, Scope, ScopeViolation, list_tenants, load_scope, scope
from ._widget import CATEGORIES, KINDS, Discovery, WidgetSpec, discover, lookup, render, spec_of, widget

__all__ = [
    "CATEGORIES", "KINDS", "Block", "Carousel", "Chart", "Discovery", "Items", "Kpi", "Layout", "List", "Map", "Param", "ParamError", "Result",
    "SourceUnavailable", "Table", "Text", "Empty", "Tiles", "Dataset", "dataset", "UUID", "WidgetDataTooLarge", "WidgetError", "WidgetSpec",
    "available", "discover", "lookup", "query", "render", "run", "spec_of", "widget",
    "NotInScope", "Scope", "ScopeViolation", "list_tenants", "load_scope", "scope",
]
