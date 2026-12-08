"""Test a marimo app as the app server will run it, from your notebook.

    from playground_helpers import run_as_app
    run_as_app("~/projects/apps/my_app.py")

The app server runs apps as its own identity, which reads the outside sources
and stores and the curated and team schemas and buckets, and writes nothing.
Your kernel can also read and write your own schema and bucket (and write
team), so an app can work for you and fail in the gallery. run_as_app runs the
whole app, every cell in order, with the helpers behaving as on the app server:
the sandbox is read as role app_view (exactly what the app server's login
holds), your own bucket is closed (curated and team stay open), and writes to
team are refused. The first error stops it, and is shown with its cause; the
gallery would only show "An internal error occurred".

What it can't stop: code that opens a connection with a URL or keys of its own
instead of the helpers, and `storage_options=s3_storage_options()` for s3://
paths (use playground:// or s3_filesystem() in apps).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from . import _bao
from ._checks import Outcome, error_line, where_in

HINTS = (
    ("bucket '", "apps read only the curated and team buckets: put the file in team, or have a pipeline publish it "
                 "to curated"),
    ("permission denied for schema", "apps read the curated and team schemas, not anyone's own: move the table "
                                     "to team, or have a pipeline asset write it to curated"),
    ("apps can't", "apps read sources, stores, curated and team, and write nothing"),
    ("does not exist", "the table isn't there for the app: is its pipeline asset merged and materialised?"),
    ("No module named", "the app server has the notebook image's packages only"),
)


class AppRun(Outcome):
    """What run_as_app() returns: an Outcome (ok, error, where, hint, detail), as check() returns for any file."""


def _run(label: str, ok: bool, seconds: float, error: str = "", detail: str = "", where: str = "") -> AppRun:
    return AppRun("app", label, ok, seconds, error=error, where=where, detail=detail, hints=HINTS)


def run_as_app(path: str | os.PathLike, *, timeout: float = 300) -> AppRun:
    """Run the marimo app at `path` as the app server would (see the module docstring); returns an AppRun that
    shows "ok" or the first error with a hint. In a notebook only (it uses your login to stand in for the app's)."""
    if _bao.mode() != "notebook":
        raise _bao.PlaygroundError("run_as_app runs in a notebook (it stands in for the app server with your login)")
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise _bao.PlaygroundError(f"No app at {p}")
    env = {**os.environ, _bao.AS_APP_ENV: "1"}
    label = f"{p.parent.name}/{p.name}"
    t0 = time.monotonic()
    try:
        proc = subprocess.run([sys.executable, str(p)], cwd=p.parent, env=env, capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return _run(label, False, time.monotonic() - t0, f"didn't finish within {timeout:.0f} s")
    seconds = time.monotonic() - t0
    if proc.returncode == 0:
        return _run(label, True, seconds)
    return _run(label, False, seconds, _error_line(proc.stderr) or f"exit code {proc.returncode}",
                (proc.stdout + "\n" + proc.stderr).strip()[-6000:], where_in(proc.stderr, p))


_error_line = error_line
