# Widgets

Each `.py` file here holds widgets: Python functions decorated with `@widget`
that read data and return built-in blocks (tables, charts, maps, KPIs, lists).
What is on `main` is live in the widget gallery (`https://widgets.<domain>`,
signed in) within about 20 seconds of a merge, and any web page with an embed
key shows it:

```html
<script type="module" src="https://widgets.<domain>/embed.js?key=<embed key>"></script>
<pg-widget name="station-card" station-id="42"></pg-widget>
```

There are no widgets yet. Start one with Claude Code (the `build-widget`
skill) or `copier copy /opt/playground/templates/widget ~/projects`, and try
it in a notebook before opening a pull request:

```python
from playground_helpers import check
check("~/projects/widgets/station_card.py")      # renders it as the widget server does
```

Or prototype it in a marimo notebook first, with nothing to clone: define the
function in a cell, draw it with `run(station_card, station_id="42")` while you
change it, then `save_widget(station_card, "stations/station_card.py")` writes
the file here for `check()` and `deliver()`. `~/examples/widget_prototype.py`
in your notebook server walks through it.

One widget per file, named after it (`station_card.py` holds `station_card`).
Widgets that belong together go in a folder of their own, with what they share
in a file starting with `_` beside them, imported relatively:

```
widgets/
  stations/
    _stations.py          # shared: queries, parameters, colours (not a widget: files starting with _ aren't)
    station_card.py       # from ._stations import station_params, latest
    station_map.py
```

Files and folders starting with `_` are not searched for widgets; anything
else in `widgets/` and its folders is. A widget's name comes from its function,
not its file or folder, so moving a file doesn't change what pages embed. The
demo set (`demo/`, made-up data; removed with it) is laid out this way: a folder
per group, `demo/_common.py` for what they all share. The full reference
(blocks, parameters, composition, formats) is in the gallery's docs,
`https://widgets.<domain>/docs`.

## Files with a fixed role

| File | Holds | Read by |
|---|---|---|
| `datasets.py` | `dataset(...)`: curated parquet files that maps draw as vector tiles | the widget server's tile route, `Tiles("curated", name)` |
| `scopes.py` | `scope_kind(...)` and `tile_scope(...)`: what tenant-safe widgets are scoped by | tenant renders, the tile gateway |

Both start empty. They are code like the widgets, reviewed in pull requests,
and loaded with them.

## Classification

`@widget(category=..., kind=..., tags=[...], emits=[...])`. Categories are
the team's own (the gallery groups by them); `kind` is `picker` (people
select something and other widgets follow it), `detail` (one thing, by id)
or `summary` (figures for a set). `emits` names the parameters its clicks pass
on (`emit=` on its blocks), so the gallery shows which widgets it can drive.
Reuse parameter names across widgets (`station_id` everywhere for a station)
so they compose.

## Tenants: showing customers their own data

A tenant is anyone outside the team we show widgets to. The platform knows
nothing about what they may see: that is data the team provides, as grants
in the sandbox schema `entitlements` (written by a pipeline, from whatever
system holds the customers' subscriptions):

| Table | Columns | |
|---|---|---|
| `entitlements.tenants` | `tenant_id`, `name`, `provider`, `external_id`, `active`, `starts`, `ends`, `version` | who; `version` changes when their grants do (it keys the cache) |
| `entitlements.grants` | `tenant_id`, `dimension`, `value` | what: `value` `*` grants every value |
| `entitlements.governed_columns` | `column_name` | columns tenants see only when granted |

The tables exist from the start, empty; the platform owns their shape. They
are written by a pipeline asset (Dagster runs as `pipelines`, which owns the
schema), so a change of what customers see is reviewed in a pull request like
any other code. A minimal one, from a table of subscriptions the team keeps:

```python
import dagster as dg
import psycopg
from playground_helpers import sandbox_url

PROVIDER = "billing"   # this asset's tenants; other providers' (the demo set's, another system's) aren't touched

@dg.asset(group_name="tenancy")
def tenants() -> dg.MaterializeResult:
    """Tenants and their grants, from curated.subscriptions (one row per customer and region).

    Never deletes a tenant: one that has gone from the subscriptions is made inactive (its tokens stop
    working, and it can come back), and only this provider's tenants and grants change."""
    with psycopg.connect(sandbox_url()) as con:   # one transaction: readers never see it half-written
        con.execute("""INSERT INTO entitlements.tenants (tenant_id, name, provider, external_id, active, starts, ends)
                       SELECT DISTINCT customer_id, customer_name, %(p)s, customer_id, true, starts, ends
                       FROM curated.subscriptions
                       ON CONFLICT (tenant_id) DO UPDATE SET name = excluded.name, active = true,
                         starts = excluded.starts, ends = excluded.ends, synced_at = now()""", {"p": PROVIDER})
        con.execute("""UPDATE entitlements.tenants SET active = false, synced_at = now()
                       WHERE provider = %(p)s AND active
                         AND tenant_id NOT IN (SELECT customer_id FROM curated.subscriptions)""", {"p": PROVIDER})
        con.execute("""DELETE FROM entitlements.grants g USING entitlements.tenants t
                       WHERE g.tenant_id = t.tenant_id AND t.provider = %(p)s""", {"p": PROVIDER})
        con.execute("""INSERT INTO entitlements.grants (tenant_id, dimension, value)
                       SELECT DISTINCT customer_id, 'region', region FROM curated.subscriptions""")
        # version keys the widget server's caches: it changes exactly when a tenant's grants do
        con.execute("""UPDATE entitlements.tenants t SET version = v.version
                       FROM (SELECT t.tenant_id, md5(coalesce(string_agg(g.dimension || '=' || g.value, ','
                                                     ORDER BY g.dimension, g.value), '')) AS version
                             FROM entitlements.tenants t LEFT JOIN entitlements.grants g USING (tenant_id)
                             WHERE t.provider = %(p)s GROUP BY t.tenant_id) v
                       WHERE t.tenant_id = v.tenant_id AND t.version IS DISTINCT FROM v.version""", {"p": PROVIDER})
        n = con.execute("SELECT count(*) FROM entitlements.tenants WHERE provider = %(p)s AND active",
                        {"p": PROVIDER}).fetchone()[0]
    return dg.MaterializeResult(metadata={"active tenants": n})
```

Tenants are never deleted, only made inactive: a token names its tenant, and
an inactive one is refused (`tenant_inactive`) where a deleted one would leave
nothing to explain it. Each provider's asset keeps to its own `provider`.

It can't be tested in a notebook (a person reads the contract, not writes
it): merge it, materialise it, and check the Tenants page of the gallery.

Dimensions are any names the team chooses (`region`, `product_line`, ...).
A tenant without a grant of a dimension sees nothing scoped by it. Three
dimensions mean something to the platform:

- `widget`: the tenant-safe widgets the tenant may use (no grants: all of them);
- `dataset`: tables in the tenant's own schema `tenant_<id>`, which
  `query("tenant", ..., dataset=...)` reads as the tenant's database role (a
  pipeline makes the schema with `entitlements.ensure_tenant(id)` and writes
  there);
- `column`: governed columns the tenant may see; others come back empty.

A widget may be shown to tenants when:

1. it says `@widget(tenant=True)`;
2. every input that picks data is scoped, `Param(..., scope="<kind>")` (ids
   must be: a `UUID` param, or one named `id` or `*_id`), with
   the kind declared in `scopes.py`. A direct kind checks the value against
   the grants of a dimension. A resolved kind looks the value up (`resolve=`)
   and checks each of its dimension values. Out of scope answers "not found",
   exactly like a value that doesn't exist;
3. aggregates it shows ("the average of ...") are computed within the tenant's
   grants: `scope()` returns them inside a tenant render.

The platform then also checks every scoped value a render emits (what a
click passes on) and drops a render that would leak; hides governed columns;
and sends a tenant's map tiles through the widget server, which applies the
source's `tile_scope(...)` (sources without one aren't shown to tenants).
`dataset(..., tenant_scope={dimension: column})` does the same for dataset
tiles.

### A tenant's own files

Every tenant has a folder of its own in the `tenants` bucket,
`tenants/tenant_<id>/` (made by the platform within minutes of a tenant
appearing). Staff upload a tenant's files there: the bucket panel "tenants"
in JupyterLab, or `tenant_path("<tenant id>", "fleet.csv")` from a notebook.
Tenants won't all have the same files.

A widget reads the files of the tenant it renders for, and may join them
with our data:

```python
@widget(title="Fleet by depot", tenant=True, tenant_files=["fleet.csv"], params={})
def fleet_by_depot():
    return Table(query("duckdb", f"""
        select f.depot, count(*) as vehicles, sum(v.visits) as visits
        from '{tenant_file("fleet.csv")}' f join 's3://curated/visits.parquet' v using (location_id)
        group by 1"""))
```

- `tenant_file(name)` is the file's `s3://` path, `tenant_files()` lists what
  this tenant has (names, sizes, dates);
- `tenant_files=[...]` names what it needs: a tenant without those files
  isn't offered the widget (its renders answer like an ungranted widget's);
- storage keeps tenants apart: a tenant render reads with that tenant's own
  login, which reaches only its folder; internal renders read no tenant files.

Test as a tenant in a notebook: `run(path, tenant="<tenant id>")`
(`list_tenants()` lists the active ones). Pages show tenants their widgets
with a tenant embed and a tenant token: the developers' side is in the
integration docs (`https://widgets.<domain>/static/integration.html`).
