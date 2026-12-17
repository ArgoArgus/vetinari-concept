"""Embeddable widgets: a Python function that reads data and returns built-in
blocks; the widget server hosts it and any web page shows it with

    <script type="module" src="https://widgets.<domain>/embed.js?key=..."></script>
    <pg-widget name="station-card" station-id="42"></pg-widget>

A widget lives in widgets/<file>.py of the projects repository:

    from playground_helpers.widgets import widget, Param, query, Kpi, Map

    def stations(q, limit):
        return query("transit", "select id::text, name from public.stations where name ilike %(q)s "
                     "order by name limit %(n)s", q=f"%{q}%", n=limit)

    @widget(title="Station card", params={"station_id": Param(str, example="42", lookup=stations)})
    def station_card(station_id: str):
        s = query("transit", "select name, region, lat, lon from public.stations where id = %(id)s",
                  id=station_id)
        return [Kpi(s, value="name", caption="region"), Map(s)]

Try it in a notebook before you open a pull request:

    from playground_helpers.widgets import run
    run("~/projects/widgets/station_card.py", station_id="42", lookups=True)
"""

from ._blocks import Block, Carousel, Chart, Empty, Items, Kpi, Layout, List, Map, Table, Text, Tiles
from ._datasets import Dataset, dataset
from ._errors import ParamError, SourceUnavailable, WidgetDataTooLarge, WidgetError
from ._params import UUID, Param
from ._query import available, query
from ._run import Result, run
from ._save import save_widget, widget_source
from ._scope import (NotInScope, Scope, ScopeKind, ScopeViolation, TileScope, list_tenants, load_scope, scope, scope_kind,
                     tile_scope)
from ._tenant_files import tenant_file, tenant_files
from ._widget import CATEGORIES, KINDS, Discovery, WidgetSpec, discover, lookup, render, spec_of, widget

__all__ = [
    "CATEGORIES", "KINDS", "Block", "Carousel", "Chart", "Discovery", "Items", "Kpi", "Layout", "List", "Map", "Param", "ParamError", "Result",
    "SourceUnavailable", "Table", "Text", "Empty", "Tiles", "Dataset", "dataset", "UUID", "WidgetDataTooLarge", "WidgetError", "WidgetSpec",
    "available", "discover", "lookup", "query", "render", "run", "save_widget", "spec_of", "widget", "widget_source",
    "NotInScope", "Scope", "ScopeKind", "ScopeViolation", "TileScope", "list_tenants", "load_scope", "scope",
    "scope_kind", "tile_scope", "tenant_file", "tenant_files",
]
