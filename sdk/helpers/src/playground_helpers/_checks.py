"""One way to test what you build, whatever it is:

    from playground_helpers import check
    check("~/projects/apps/my_app.py")                  # as the app server runs it
    check("~/projects/widgets/station_card.py")         # as the widget server renders it (its example params)
    check("~/projects/widgets/station_card.py", station_id="42")
    check("~/projects/pipelines/pipelines/assets/x.py") # as Dagster runs it, into your own schema

The folder decides which test runs: apps/ -> run_as_app, widgets/ -> widgets.run,
pipelines/ -> run_asset. Each returns an Outcome: "ok" with what it produced, or
the first error, where in your file it happened, and a hint. Outcomes never
raise for a failure in your code, so the same call works in a cell, through MCP
(the text form is what an agent reads) and in a loop over files.
"""

from __future__ import annotations

import html
import re
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from . import _bao

KINDS = {"apps": "app", "widgets": "widget", "pipelines": "asset"}
AS = {"app": "ran as the app server would run it",
      "widget": "rendered as the widget server would render it",
      "asset": "materialised as Dagster would run it"}
RUNNER = {"app": "the app server", "widget": "the widget server", "asset": "Dagster"}


@dataclass
class Outcome:
    """What check(), run_as_app() and run_asset() return."""

    kind: str                     # app, widget or asset
    path: str
    ok: bool
    seconds: float
    summary: str = ""             # what it produced
    error: str = ""               # the exception's own line
    where: str = ""               # file:line in your code, when known
    detail: str = ""              # the traceback and anything it printed
    warnings: list[str] = field(default_factory=list)
    preview: str = field(default="", repr=False)    # HTML drawn under it (a widget)
    hints: tuple = field(default=(), repr=False)    # (text in the error, hint)
    render: object = field(default=None, repr=False)  # a widget's run() result

    def png(self, width: int = 720, theme: str = "light"):
        """A widget's picture (see widgets.run(...).png()): an agent working through MCP can look at it."""
        if self.render is None:
            raise _bao.PlaygroundError("only a widget that rendered has a picture" if self.kind == "widget"
                                       else f"pictures are for widgets; this is an {self.kind}")
        return self.render.png(width, theme)

    @property
    def hint(self) -> str:
        return next((h for needle, h in self.hints if needle in self.error), "")

    def __str__(self) -> str:
        if self.ok:
            out = f"ok: {self.path} {AS[self.kind]} ({self.seconds:.1f} s)"
            out += f"\n  {self.summary}" if self.summary else ""
        else:
            out = f"FAILED as {RUNNER[self.kind]} would run it: {self.path}\n  " + \
                  (f"{self.where}: " if self.where else "") + self.error
            out += f"\n  hint: {self.hint}" if self.hint else ""
        out += "".join(f"\n  warning: {w}" for w in self.warnings)
        return out

    __repr__ = __str__

    def _repr_html_(self) -> str:
        colour = "#1d7a3d" if self.ok else "#b3261e"
        body = html.escape(str(self)).replace("\n", "<br>")
        more = (f"<details><summary>details</summary><pre style='white-space:pre-wrap'>{html.escape(self.detail)}</pre>"
                "</details>") if not self.ok and self.detail else ""
        return (f"<div style='border-left:3px solid {colour};padding:6px 10px;font-family:sans-serif'>{body}{more}</div>"
                + self.preview)

    def _mime_(self):     # marimo
        return "text/html", self._repr_html_()


def error_line(text: str) -> str:
    """The exception's own line ("psycopg.errors.InsufficientPrivilege: permission denied ..."): the last line
    of a traceback that names an exception; some (psycopg) add context lines after it, such as the SQL."""
    lines = [l for l in text.splitlines() if l.strip()]
    named = [l for l in lines if re.match(r"^[A-Za-z_][\w.]*(Error|Exception|Privilege|Warning|Exit|Interrupt)\w*: ", l)]
    return (named or lines or [""])[-1].strip()


def where_in(stack: str, path: Path) -> str:
    """'name.py:42' for the last frame of a traceback that is in `path`."""
    hits = re.findall(r'File "([^"]+)", line (\d+)', stack)
    lines = [n for f, n in hits if Path(f).name == path.name and Path(f).resolve() == path.resolve()]
    return f"{path.name}:{lines[-1]}" if lines else ""


def failed(kind: str, path: Path, label: str, t0: float, exc: BaseException, hints: tuple) -> Outcome:
    stack = "".join(traceback.format_exception(exc))
    return Outcome(kind, label, False, time.monotonic() - t0, error=error_line(stack) or repr(exc),
                   where=where_in(stack, path), detail=stack[-6000:], hints=hints)


def kind_of(path: Path) -> str:
    """app, widget or asset, from the nearest folder named apps, widgets or pipelines."""
    for parent in path.parents:
        if parent.name in KINDS:
            return KINDS[parent.name]
    raise _bao.PlaygroundError(f"{path} isn't in an apps/, widgets/ or pipelines/ folder, so check() can't tell "
                               "what it is: use run_as_app(), widgets.run() or run_asset()")


WIDGET_HINTS = (
    ("permission denied for schema", "widgets read curated and the sources, not anyone's own schema: have a "
                                     "pipeline asset write the table to curated"),
    ("does not exist", "the table isn't there for the widget server: is its pipeline asset merged and materialised?"),
    ("No module named", "the widget server has a fixed set of packages (the notebook image's helpers and their "
                        "dependencies); ask the platform team before relying on another"),
    ("expected one widget", "pick one with check('file.py::widget-name')"),
)


def check(target, *, partition: str | None = None, tenant: str | None = None, **params) -> Outcome:
    """Test an app, widget or pipeline asset as the platform will run it; see the module docstring.

    `file.py::name` picks one widget or asset in a file with several. Widgets: keyword arguments are the
    widget's parameters (its examples otherwise), `tenant=` renders as that tenant. Assets: `partition=`
    picks a partition (the last one otherwise)."""
    text = str(target)
    name = None
    if "::" in text:
        text, name = text.split("::", 1)
    path = Path(text).expanduser().resolve()
    if not path.is_file():
        raise _bao.PlaygroundError(f"No file at {path}")
    kind = kind_of(path)
    if kind == "app":
        from .apps import run_as_app
        return run_as_app(path)
    if kind == "asset":
        from .pipelines import run_asset
        return run_asset(f"{path}::{name}" if name else path, partition=partition)
    return _check_widget(path, name, tenant, params)


def _check_widget(path: Path, name: str | None, tenant: str | None, params: dict) -> Outcome:
    from .widgets._run import run
    from .widgets._widget import widgets_root
    root = widgets_root(path)
    label = f"widgets/{path.resolve().relative_to(root).as_posix()}" + (f"::{name}" if name else "")
    t0 = time.monotonic()
    try:
        r = run(f"{path}::{name}" if name else path, params or None, quiet=True, tenant=tenant)
    except Exception as e:  # noqa: BLE001  (anything the widget raised is the answer)
        return failed("widget", path, label, t0, e, WIDGET_HINTS)
    return Outcome("widget", label, True, r.ms / 1000, summary=r.summary(),
                   warnings=list(r.warnings) + _connections(path, r.json.get("widget")),
                   preview=r.html(), hints=WIDGET_HINTS, render=r)


def _connections(path: Path, name: str | None) -> list[str]:
    """How this widget connects to the others in its folder (names emitted and taken, ids that can be fed):
    the warnings the gallery shows under "To tidy", for this widget. Nothing if the folder can't be read."""
    from .widgets import discover
    from .widgets._widget import widgets_root
    try:
        found = discover(widgets_root(path), prefix="pgw_connections")
    except Exception:  # noqa: BLE001  (the render already passed; this is advice)
        return []
    return [p["error"] for p in found.problems if p.get("warning") and p.get("widget") == name]
