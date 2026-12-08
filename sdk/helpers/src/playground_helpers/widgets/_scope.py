"""Tenant scope: what one tenant may see, and the checks that keep a widget to it.

A tenant is anyone we show data to (an M360 subscription, or a customer we
define ourselves). The `entitlements` pipeline writes their grants to the
sandbox schema `entitlements`; this module turns one tenant's grants into a
Scope and checks a widget's inputs and output against it. The widget server
and run(..., tenant=...) in a notebook share this code.

Widget authors don't call the checks: they mark the inputs that pick data,

    Param("uuid", scope="location")    a location: must be in the tenant's countries,
                                       provinces and location types
    Param("uuid", scope="boundary")    an administrative boundary (boundaries_africa): in the
                                       tenant's countries and, if it is limited to provinces,
                                       inside one of them
    Param(str, scope="admin_1")        a province: must be in the tenant's countries
                                       and provinces (forced when it has exactly one)
    Param(str, scope="country")        an ISO country code (forced when it has one)

and declare @widget(tenant=True). A location the tenant can't see answers
exactly like one that doesn't exist (not_found), so ids can't be probed.

Inside a tenant render, scope() returns the Scope (None otherwise), for the
widgets that aggregate (e.g. "peers" only within the tenant's countries and
types). query() hides governed columns the tenant may not view (as NULL), and
query("tenant", ..., dataset=...) reads the tenant's own schema (tenant_<id>), as
the tenant's database role: Postgres, not the widget, keeps other tenants out.
"""

from __future__ import annotations

import contextvars
import json
import threading
import time
from dataclasses import asdict, dataclass, field

from ._errors import WidgetError

KINDS = ("location", "boundary", "admin_1", "country")
# Emitted params checked by name even when the widget doesn't take them as inputs (a list of
# accounts emits location_id for a profile to follow): what a tenant render passes on stays in scope.
EMIT_KINDS = {"location_id": "location", "boundary_id": "boundary", "province": "admin_1", "admin_1": "admin_1",
              "country": "country"}


def _kinds(spec) -> dict[str, str]:
    return {**EMIT_KINDS, **{n: p.scope for n, p in spec.params.items() if getattr(p, "scope", None)}}
CACHE_SECONDS = 60
_current: contextvars.ContextVar = contextvars.ContextVar("playground_widget_scope", default=None)


class NotInScope(WidgetError):
    """An input points at something the tenant can't see. Worded like a missing id on purpose."""

    code = "not_found"
    status = 404


class ScopeViolation(WidgetError):
    """A tenant render produced ids outside the tenant's scope; the render is dropped."""

    code = "scope_violation"
    status = 500


class NotForTenants(WidgetError):
    """The widget isn't marked tenant=True, or the tenant isn't granted it."""

    code = "widget_not_granted"     # (widget_not_allowed is the embed key's own widget list)
    status = 403


@dataclass(frozen=True)
class Scope:
    tenant: str
    name: str = ""
    provider: str = ""
    version: str = ""
    countries: tuple[str, ...] = ()           # ISO codes, or ("*",)
    country_names: dict = field(default_factory=dict)   # code -> admin_0 name the warehouse and Martin use
    admin_1: tuple[str, ...] = ()             # provinces; empty: all of each country
    location_types: tuple[str, ...] = ()      # location type ids, or ("*",)
    location_type_names: tuple[str, ...] = ()
    fields: tuple[str, ...] = ()              # viewable governed columns, or ("*",)
    governed: tuple[str, ...] = ()            # every governed column (location_features fields)
    datasets: tuple[str, ...] = ()            # tables in the tenant's own schema
    widgets: tuple[str, ...] = ()             # empty: any tenant-safe widget
    starts: str | None = None                 # validity (ISO dates), for showing it
    ends: str | None = None
    data_schema: str | None = None            # the tenant's own schema (and group role): tenant_<id>

    @property
    def fingerprint(self) -> str:
        return f"{self.tenant}@{self.version}"

    @property
    def country_code(self) -> str | None:
        """The tenant's country when it has exactly one."""
        return self.countries[0] if len(self.countries) == 1 and self.countries[0] != "*" else None

    @property
    def country_name(self) -> str | None:
        return self.country_names.get(self.country_code) if self.country_code else None

    def allows_country(self, code: str | None) -> bool:
        return "*" in self.countries or (code is not None and code in self.countries)

    def allows_admin_1(self, name: str | None) -> bool:
        return not self.admin_1 or (name is not None and name in self.admin_1)

    def allows_type(self, type_id: str | None) -> bool:
        return "*" in self.location_types or (type_id is not None and str(type_id) in self.location_types)

    def allows_widget(self, name: str) -> bool:
        return not self.widgets or name in self.widgets

    def viewable(self, column: str) -> bool:
        return column not in self.governed or "*" in self.fields or column in self.fields

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, d: dict) -> "Scope":
        tuples = {k: tuple(v) for k, v in d.items() if isinstance(v, list)}
        return cls(**{**d, **tuples})


def scope() -> Scope | None:
    """The tenant this render is for, or None (an internal render)."""
    return _current.get()


def _set(s: Scope | None):
    return _current.set(s)


def _reset(token) -> None:
    _current.reset(token)


# --- reading entitlements ---------------------------------------------------------------

def _sandbox():
    import psycopg

    from ..credentials import sandbox_url

    return psycopg.connect(sandbox_url(), connect_timeout=10, autocommit=True,
                           options="-c default_transaction_read_only=on -c statement_timeout=10000")


_cache: dict[str, tuple[float, Scope | None]] = {}
_lock = threading.Lock()


def load_scope(tenant: str, *, fresh: bool = False, current_only: bool = True) -> Scope | None:
    """The tenant's Scope, or None if it doesn't exist, isn't active or is outside its validity window
    (current_only=False: whatever its state, for staff looking at it). Cached for a minute per process."""
    now = time.time()
    key = tenant if current_only else f"any:{tenant}"
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] > now and not fresh:
            return hit[1]
    current = "AND active AND (starts IS NULL OR starts <= now()) AND (ends IS NULL OR ends > now())" if current_only else ""
    with _sandbox() as con:
        row = con.execute(f"""
            SELECT name, provider, version, starts::date::text, ends::date::text,
                   entitlements.tenant_name(tenant_id) FROM entitlements.tenants
            WHERE tenant_id = %s {current}""", (tenant,)).fetchone()
        s = None
        if row:
            g: dict[str, list[str]] = {}
            for dim, value in con.execute("SELECT dimension, value FROM entitlements.grants WHERE tenant_id = %s "
                                          "ORDER BY dimension, value", (tenant,)):
                g.setdefault(dim, []).append(value)
            countries = tuple(g.get("country", ()))
            names = dict(con.execute("SELECT code, name FROM entitlements.countries WHERE code = ANY(%s)",
                                     (list(countries),)).fetchall())
            types = tuple(g.get("location_type", ()))
            type_names = tuple(r[0] for r in con.execute(
                "SELECT name FROM entitlements.location_types WHERE location_type_id = ANY(%s) ORDER BY name",
                (list(types),)))
            governed = tuple(r[0] for r in con.execute("SELECT column_name FROM entitlements.fields"))
            s = Scope(tenant=tenant, name=row[0], provider=row[1], version=row[2], countries=countries,
                      country_names=names, admin_1=tuple(g.get("admin_1", ())), location_types=types,
                      location_type_names=type_names, fields=tuple(g.get("field", ())), governed=governed,
                      datasets=tuple(g.get("dataset", ())), widgets=tuple(g.get("widget", ())),
                      starts=row[3], ends=row[4], data_schema=row[5])
    with _lock:
        _cache[key] = (now + CACHE_SECONDS, s)
    return s


def list_tenants(*, demo_only: bool = False, everyone: bool = False) -> list[dict]:
    """Tenants that are active now: [{tenant, name, provider, countries, demo}] (everyone=True: all of them,
    with their state and grant counts, for staff)."""
    current = "t.active AND (t.starts IS NULL OR t.starts <= now()) AND (t.ends IS NULL OR t.ends > now())"
    with _sandbox() as con:
        rows = con.execute(f"""
            SELECT t.tenant_id, t.name, t.provider, t.demo,
                   coalesce(array_agg(g.value ORDER BY g.value) FILTER (WHERE g.dimension = 'country'), '{{}}'),
                   {current} AS is_current, t.active, t.starts::date::text, t.ends::date::text, t.external_id,
                   t.synced_at::text,
                   count(*) FILTER (WHERE g.dimension = 'location_type'), count(*) FILTER (WHERE g.dimension = 'field'),
                   bool_or(g.dimension = 'location_type' AND g.value = '*'), bool_or(g.dimension = 'field' AND g.value = '*')
            FROM entitlements.tenants t LEFT JOIN entitlements.grants g USING (tenant_id)
            WHERE {"true" if everyone else current} {"AND t.demo" if demo_only else ""}
            GROUP BY t.tenant_id, t.name, t.provider, t.demo, t.active, t.starts, t.ends, t.external_id, t.synced_at
            ORDER BY t.provider DESC, t.name""").fetchall()
    out = []
    for r in rows:
        d = {"tenant": r[0], "name": r[1], "provider": r[2], "demo": bool(r[3]), "countries": list(r[4])}
        if everyone:
            d.update(current=bool(r[5]), active=bool(r[6]), starts=r[7], ends=r[8], external_id=r[9], synced_at=r[10],
                     location_types="all" if r[13] else int(r[11]), fields="all" if r[14] else int(r[12]))
        out.append(d)
    return out


# --- checks ------------------------------------------------------------------------------

def locations_in_scope(s: Scope, ids) -> set[str]:
    """The subset of location ids the tenant may see."""
    import uuid

    good = set()
    for i in ids:
        try:
            good.add(str(uuid.UUID(str(i))))
        except (ValueError, TypeError, AttributeError):
            pass                        # not an id at all: not in scope
    if not good:
        return set()
    with _sandbox() as con:
        rows = con.execute("""SELECT location_id::text, country_code, location_type_id::text, admin_1
                              FROM entitlements.scope_locations WHERE location_id = ANY(%s::uuid[])""",
                           (sorted(good),)).fetchall()
    return {r[0] for r in rows if s.allows_country(r[1]) and s.allows_type(r[2]) and s.allows_admin_1(r[3])}


def boundaries_in_scope(s: Scope, ids) -> set[str]:
    """The subset of boundary ids (boundaries_africa) the tenant may see: in its countries and, when it is
    limited to provinces, a province of those or inside one (a whole country isn't, then)."""
    import uuid

    good = set()
    for i in ids:
        try:
            good.add(str(uuid.UUID(str(i))))
        except (ValueError, TypeError, AttributeError):
            pass
    if not good:
        return set()
    with _sandbox() as con:
        rows = con.execute("""SELECT boundary_id::text, country_code, admin_level, province
                              FROM entitlements.scope_boundaries WHERE boundary_id = ANY(%s::uuid[])""",
                           (sorted(good),)).fetchall()
    return {r[0] for r in rows if s.allows_country(r[1]) and (not s.admin_1 or (r[2] >= 1 and r[3] in s.admin_1))}


def admin_1_in_scope(s: Scope, name: str) -> bool:
    if not s.allows_admin_1(name):
        return False
    with _sandbox() as con:
        codes = [r[0] for r in con.execute("SELECT DISTINCT country_code FROM entitlements.scope_areas WHERE admin_1 = %s",
                                           (name,))]
    return any(s.allows_country(c) for c in codes)


def check_params(spec, values: dict, s: Scope) -> dict:
    """Check (and where the tenant has exactly one value, force) a widget's scoped inputs."""
    out = dict(values)
    for name, p in spec.params.items():
        kind = getattr(p, "scope", None)
        if not kind:
            continue
        v = out.get(name)
        if v in (None, ""):
            if kind == "country" and s.country_code:
                out[name] = s.country_code
            elif kind == "admin_1" and len(s.admin_1) == 1:
                out[name] = s.admin_1[0]
            continue
        ok = (str(v) in locations_in_scope(s, [v]) if kind == "location"
              else str(v) in boundaries_in_scope(s, [v]) if kind == "boundary"
              else admin_1_in_scope(s, str(v)) if kind == "admin_1"
              else s.allows_country(str(v)))
        if not ok:
            raise NotInScope(f"{name}: not found")
    return out


def emitted(spec, blocks: list[dict]) -> dict[str, set]:
    """Values of scoped params that the widget's blocks emit (what a click would pass on)."""
    kinds = _kinds(spec)
    out: dict[str, set] = {}

    def add(params):
        for k, v in (params or {}).items():
            if k in kinds and v not in (None, ""):
                out.setdefault(k, set()).add(str(v))

    def walk(node):
        # Blocks attach what a click passes on as a "params" dict: List and Carousel
        # items, Map points and shapes. Collect every one, wherever it sits, so a new
        # block (or a new place in an old one) can't emit ids that are never checked.
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "params" and isinstance(v, dict):
                    add(v)
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for b in blocks:
        walk(b)
        # Tables and charts emit columns of their rows instead.
        emit = b.get("emit") or {}
        if emit and b.get("type") == "table":
            keys = [c["key"] for c in b.get("columns", [])]
            for r in b.get("rows", ()):
                add({p: r[keys.index(c)] for p, c in emit.items() if c in keys})
        if emit and b.get("type") == "chart":
            cols = b["data"]["columns"]
            for r in b["data"]["rows"]:
                add({p: r[cols.index(c)] for p, c in emit.items() if c in cols})
    return out


def check_output(spec, blocks: list[dict], s: Scope) -> None:
    """Every scoped id a tenant render emits must be in the tenant's scope; otherwise the render is dropped."""
    kinds = _kinds(spec)
    for name, values in emitted(spec, blocks).items():
        kind = kinds[name]
        if kind == "location":
            bad = values - locations_in_scope(s, values)
        elif kind == "boundary":
            bad = values - boundaries_in_scope(s, values)
        elif kind == "admin_1":
            bad = {v for v in values if not admin_1_in_scope(s, v)}
        else:
            bad = {v for v in values if not s.allows_country(v)}
        if bad:
            raise ScopeViolation(f"{spec.name} emitted {len(bad)} {name} value(s) outside tenant {s.tenant}'s "
                                 f"scope; the render was dropped")


def mask(df, s: Scope | None):
    """Governed columns the tenant may not view, as NULL (so widgets that skip empty values just work)."""
    if s is None or df is None or not len(df.columns):
        return df
    hidden = [c for c in df.columns if not s.viewable(str(c))]
    if hidden:
        df = df.copy()
        for c in hidden:
            df[c] = None
    return df


def describe(s: Scope) -> dict:
    """What a tenant render's layout says about its scope (no grants beyond what the page needs to explain itself)."""
    return {"tenant": s.tenant, "name": s.name, "countries": list(s.countries),
            "admin_1": list(s.admin_1) or None, "location_types": len(s.location_types)
            if "*" not in s.location_types else "all", "fields": "all" if "*" in s.fields else len(s.fields)}


def entitlements(s: Scope) -> dict:
    """What a tenant is entitled to, in words, for a page to show its own user (not other tenants')."""
    def every(v):
        return "*" in v
    return {"tenant": s.tenant, "name": s.name, "provider": s.provider, "starts": s.starts, "ends": s.ends,
            "countries": "all" if every(s.countries) else [{"code": c, "name": s.country_names.get(c, c)} for c in s.countries],
            "provinces": list(s.admin_1) or "all",
            "location_types": "all" if every(s.location_types) else list(s.location_type_names),
            "fields": "all" if every(s.fields) else sorted(s.fields),
            "hidden_fields": 0 if every(s.fields) else len(set(s.governed) - set(s.fields)),
            "datasets": list(s.datasets), "data_schema": s.data_schema,
            "widgets": list(s.widgets) or "any tenant-safe widget"}


def dumps(s: Scope) -> str:
    return json.dumps(s.to_json())
