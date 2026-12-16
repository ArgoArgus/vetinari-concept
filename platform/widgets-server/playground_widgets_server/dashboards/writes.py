"""Writing dashboards (the gallery's builder), through the widget server's writer login (dashboards_writer: these
tables only, no DELETE). Each function is one transaction; a WriteError is the editor's to fix (a name taken, a
stale draft)."""

from __future__ import annotations

from .layout import NAME


class WriteError(Exception):
    def __init__(self, code: str, status: int, message: str):
        super().__init__(message)
        self.code, self.status, self.message = code, status, message


def _writer():
    import psycopg

    from playground_helpers import _bao, _config
    from playground_helpers.credentials import _url

    data = _bao.read("db-sandbox/static-creds/dashboards_writer")["data"]
    url = _url("postgresql", data["username"], data["password"], _config.sandbox_host(), _config.sandbox_port(),
               _config.sandbox_db(), "sslmode=require")
    return psycopg.connect(url, connect_timeout=10, options="-c statement_timeout=10000")


def create(name: str, layout: dict, by: str) -> int:
    """A new dashboard with its first version, a draft."""
    if not NAME.match(name or ""):
        raise WriteError("param_invalid", 400, "names: lowercase letters, digits and dashes, starting with a letter")
    from psycopg.types.json import Jsonb

    with _writer() as con, con.transaction():
        if con.execute("SELECT 1 FROM dashboards.dashboards WHERE name = %s", (name,)).fetchone():
            raise WriteError("name_taken", 409, f"there is already a dashboard {name!r} (perhaps archived)")
        con.execute("INSERT INTO dashboards.dashboards (name, title, created_by) VALUES (%s, %s, %s)",
                    (name, layout.get("title") or name, by))
        con.execute("INSERT INTO dashboards.versions (dashboard, version, status, layout, created_by) "
                    "VALUES (%s, 1, 'draft', %s, %s)", (name, Jsonb(layout), by))
    return 1


def _current(con, name: str) -> tuple[int, str, int]:
    """(current version, its status, the highest version number) with the rows locked; WriteError if none. The
    current version is the latest that isn't a discarded draft."""
    rows = con.execute("SELECT version, status FROM dashboards.versions WHERE dashboard = %s ORDER BY version DESC "
                       "FOR UPDATE", (name,)).fetchall()
    if not rows:
        raise WriteError("not_found", 404, f"no dashboard {name!r}")
    cur = next(((v, s) for v, s in rows if s != "discarded"), None)
    if cur is None:
        raise WriteError("not_found", 404, f"{name} has only discarded drafts: restore one from History")
    return cur[0], cur[1], rows[0][0]


def save_draft(name: str, layout: dict, base: int, by: str) -> int:
    """Save the layout as the draft: the current version, if it is a draft and still the one the editor started
    from (`base`), else a new draft after the latest. Returns the draft's version."""
    from psycopg.types.json import Jsonb

    with _writer() as con, con.transaction():
        cur, status, top = _current(con, name)
        if cur != base:
            raise WriteError("stale_draft", 409, f"{name} has changed since you opened it (now version {cur}): "
                                                 "reload to see the latest")
        con.execute("UPDATE dashboards.dashboards SET title = %s WHERE name = %s", (layout.get("title") or name, name))
        if status == "draft":
            con.execute("UPDATE dashboards.versions SET layout = %s, created_by = %s, created_at = now() "
                        "WHERE dashboard = %s AND version = %s", (Jsonb(layout), by, name, cur))
            return cur
        con.execute("INSERT INTO dashboards.versions (dashboard, version, status, layout, created_by) "
                    "VALUES (%s, %s, 'draft', %s, %s)", (name, top + 1, Jsonb(layout), by))
        return top + 1


def _set_aside(con, name: str, version: int, by: str, why: str) -> None:
    con.execute("UPDATE dashboards.versions SET status = 'discarded', note = concat_ws(' · ', note, %s::text) "
                "WHERE dashboard = %s AND version = %s AND status = 'draft'", (f"{why} by {by}", name, version))


def discard(name: str, base: int, by: str) -> int | None:
    """Set the draft (`base`, the current version) aside: it is kept as 'discarded' (History brings it back) and
    the dashboard is back at its latest published version, which is returned (None: never published)."""
    with _writer() as con, con.transaction():
        cur, status, _ = _current(con, name)
        if cur != base or status != "draft":
            raise WriteError("stale_draft", 409, f"version {base} of {name} isn't its current draft: reload")
        _set_aside(con, name, cur, by, "discarded")
        row = con.execute("SELECT max(version) FROM dashboards.versions WHERE dashboard = %s AND status = 'published'",
                          (name,)).fetchone()
        return row[0] if row else None


def restore(name: str, version: int, base: int, by: str) -> int:
    """Make an earlier version (a draft, a discarded draft or a published one) the draft again, as a new version.
    A current draft (`base`) is set aside first (kept, as 'discarded')."""
    with _writer() as con, con.transaction():
        cur, status, top = _current(con, name)
        if cur != base:
            raise WriteError("stale_draft", 409, f"{name} has changed since you opened it (now version {cur}): reload")
        if con.execute("SELECT 1 FROM dashboards.versions WHERE dashboard = %s AND version = %s",
                       (name, version)).fetchone() is None:
            raise WriteError("not_found", 404, f"{name} has no version {version}")
        if status == "draft":
            _set_aside(con, name, cur, by, f"set aside for version {version}")
        con.execute("INSERT INTO dashboards.versions (dashboard, version, status, layout, note, created_by) "
                    "SELECT dashboard, %s, 'draft', layout, %s, %s FROM dashboards.versions "
                    "WHERE dashboard = %s AND version = %s", (top + 1, f"from version {version}", by, name, version))
        return top + 1


def publish(name: str, version: int, note: str, by: str) -> int:
    """Publish the draft `version` (it must be the latest, and a draft; the caller has checked it)."""
    with _writer() as con, con.transaction():
        row = con.execute("SELECT version, status FROM dashboards.versions WHERE dashboard = %s ORDER BY version DESC LIMIT 1 "
                          "FOR UPDATE", (name,)).fetchone()
        if row is None or row[0] != version or row[1] != "draft":
            raise WriteError("stale_draft", 409, f"version {version} of {name} isn't its latest draft")
        con.execute("UPDATE dashboards.versions SET status = 'published', note = %s, created_by = %s, created_at = now() "
                    "WHERE dashboard = %s AND version = %s", (note or None, by, name, version))
        con.execute("UPDATE dashboards.dashboards SET archived_at = NULL WHERE name = %s", (name,))
    return version


def rollback(name: str, version: int, by: str) -> int:
    """Publish an earlier version's layout again, as a new version."""
    with _writer() as con, con.transaction():
        src = con.execute("SELECT layout FROM dashboards.versions WHERE dashboard = %s AND version = %s",
                          (name, version)).fetchone()
        if src is None:
            raise WriteError("not_found", 404, f"{name} has no version {version}")
        cur, status, latest = _current(con, name)
        if status == "draft":          # an open draft is set aside (kept: History brings it back)
            _set_aside(con, name, cur, by, f"set aside when version {version} was published again")
        con.execute("INSERT INTO dashboards.versions (dashboard, version, status, layout, note, created_by) "
                    "SELECT %s, %s, 'published', layout, %s, %s FROM dashboards.versions WHERE dashboard = %s AND version = %s",
                    (name, latest + 1, f"rolled back to version {version}", by, name, version))
    return latest + 1


def archive(name: str, by: str) -> bool:
    with _writer() as con, con.transaction():
        return con.execute("UPDATE dashboards.dashboards SET archived_at = now() WHERE name = %s AND archived_at IS NULL "
                           "RETURNING name", (name,)).fetchone() is not None


def assign(name: str, rule: dict, note: str, by: str) -> int:
    from psycopg.types.json import Jsonb

    with _writer() as con, con.transaction():
        have = con.execute("SELECT id FROM dashboards.assignments WHERE dashboard = %s AND removed_at IS NULL AND rule = %s",
                           (name, Jsonb(rule))).fetchone()
        if have:
            return have[0]
        return con.execute("INSERT INTO dashboards.assignments (dashboard, rule, note, created_by) VALUES (%s, %s, %s, %s) "
                           "RETURNING id", (name, Jsonb(rule), note or None, by)).fetchone()[0]


def unassign(name: str, rule_id: int, by: str) -> bool:
    with _writer() as con, con.transaction():
        return con.execute("UPDATE dashboards.assignments SET removed_at = now(), removed_by = %s WHERE id = %s AND "
                           "dashboard = %s AND removed_at IS NULL RETURNING id", (by, rule_id, name)).fetchone() is not None
