"""Dashboards: layouts of widgets, stored as data (docs/dashboards-plan.md).

A dashboard is a name, a title, an audience and a layout per device type. Its versions live in the sandbox
database (schema `dashboards`, made by the identity chart's sandbox bootstrap); staff publish them
(playgroundctl dashboard-publish now, the gallery's builder later). The widget server only reads them.

Audience:
- `tenant`: for customers' pages. Only tenant-safe widgets; shown through tenant embeds that list it, to
  the tenants its assignment rules match.
- `internal`: for the team's own tools. Any widget; shown only through internal (unscoped) embeds that list
  it, and in the gallery. Never to a tenant.

The layout (format version 1):

    {"title": "...", "description": "...", "audience": "tenant" | "internal",
     "filters": [FILTER, ...],
     "layouts": {"desktop": LAYOUT, "tablet": LAYOUT | {"derived_from": "desktop"}, "phone": ...},
     "export": EXPORT (optional)}

    EXPORT = {"pdf": true, "orientation": "landscape" | "portrait", "leave_out": [ITEM_ID, ...]}
             Viewers get an Export control (at the top bar's end): they set the filters, pick the widgets (those in
             leave_out start unticked) and the page, and the browser makes a PDF of what they see. Without it
             (or pdf false) there is no control and embed.js refuses to export it.

    FILTER = {"id": "region", "label": "Region", "dimension": "region" (optional),
              "options": {"widget": NAME, "param": NAME} (optional),
              "follow": {"from": ITEM_ID | [ITEM_ID, ...], "param": NAME} (optional)}
             A dropdown. Its options (filter_values): the `options` widget parameter's choices or server-side
             lookup if given; else the choices of the parameters bound to it, else the lookup of one of them;
             else the values granted in `dimension`. A dimension also keeps the options to a tenant's grants.
             A lookup that takes other parameters of its widget (lookup(q, limit, category=None)) makes the
             dropdown depend on the filters bound to them (`depends`): a Subcategory follows its Category.
             `follow`: a selection in those items that carries `param` sets the filter (a click on a chart
             narrows the whole page; All clears it).
    LAYOUT = {"canvas": [ITEM, ...], "top": {"items": [ITEM, ...]}, "left": DRAWER, "right": DRAWER}
             (the top bar and the drawers are optional; the top bar is fixed above the canvas and holds filters)
    ITEM   = {"id", "widget": NAME | "kind": "filters", "x", "y", "w", "h", "z", "attrs", "params"}
             canvas: x and w in columns of GRID, y in rows of 8px, h rows or "fill" / "auto"
             a filters item may list which filters it shows ("filters": [FILTER_ID, ...]; default all)
    DRAWER = {"width": px, "mode": "overlay" | "push", "open": bool,
              "states": [{"id", "title", "when": null | {"from": ITEM_ID, "param": NAME | [NAME, ...]},
                          "items": [ITEM, ...]}]}                        (drawer items: no x/y/w)
    params: {PARAM: {"value": "7"} | {"filter": FILTER_ID} | {"from": ITEM_ID | [ITEM_ID, ...], "param": NAME}}
            "*": {"from": ...} takes everything those items emit which the widget accepts. `when.from` may also
            name several items: the state shows on a selection in any of them.

Assignment rules (tenant dashboards): a tenant may open the dashboard when any rule matches; every condition
in a rule must hold: {"tenants": [ID, ...], "provider": NAME, "grants": [{"dimension", "value", "exactly"}]}.
"""

from .checks import check_shape, check_widgets, has_errors, needs, problems
from .filters import bound_params, choice_display, filter_values, lookup_depends, options_source
from .layout import AUDIENCES, DEVICES, GRID, ID, ITEM_ATTRS, KINDS, MODES, NAME, blank, sources, widgets_used
from .rules import check_rule, describe, matches, tenant_may_open
from .store import TTL, Dashboards, history, load_version, summary
from .writes import WriteError, archive, assign, create, discard, publish, restore, rollback, save_draft, unassign

__all__ = ["AUDIENCES", "DEVICES", "GRID", "ID", "ITEM_ATTRS", "KINDS", "MODES", "NAME", "TTL", "Dashboards", "WriteError",
           "archive", "assign", "blank", "bound_params", "check_rule", "check_shape", "check_widgets", "choice_display",
           "create", "describe", "discard", "filter_values", "has_errors", "history", "load_version", "lookup_depends",
           "matches", "needs", "options_source", "problems", "publish", "restore", "rollback", "save_draft", "sources",
           "summary", "tenant_may_open", "unassign", "widgets_used"]
