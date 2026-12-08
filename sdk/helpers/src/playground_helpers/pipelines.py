"""Write pipeline assets that you can test in a notebook before they are merged.

    import dagster as dg
    from playground_helpers import target_schema

    @dg.asset
    def outlets_per_province():
        schema = target_schema()          # curated when Dagster runs it; your own schema in a notebook
        con.execute(f'CREATE TABLE sb."{schema}".outlets_per_province AS ...')

Then, in a notebook:

    from playground_helpers import run_asset          # or check(...), which picks the test from the folder
    run_asset("~/projects/pipelines/pipelines/assets/outlets.py")

run_asset materialises the asset in your kernel the way Dagster does (the same
code, an in-memory Dagster instance, the asset's own partition), reading what a
pipeline reads and writing to your own schema, which you can then query. Only
Dagster writes curated, entitlements and the tenant schemas; in a notebook you
can't, so an asset that names them directly fails here with a hint.

Upstream assets are read where they are live (curated): materialise them in
Dagster first, or test the chain by running each asset in order and reading
from target_schema() in the downstream one while you develop.
"""

from __future__ import annotations

import importlib
import logging
import sys
import time
from pathlib import Path

from . import _bao
from ._checks import Outcome, error_line, failed, where_in

HINTS = (
    ("permission denied for schema curated", "in a notebook an asset writes to your own schema: write through "
                                             "target_schema() (sb.\"{schema}\".table), which is curated when Dagster "
                                             "runs it"),
    ("permission denied for schema", "in a notebook you write only your own schema (and team); Dagster writes "
                                     "curated, entitlements and the tenant schemas: write through "
                                     "target_schema(\"<schema>\")"),
    ("must be owner of", "that table belongs to Dagster's login (curated, entitlements or a tenant schema): in a "
                         "notebook, write through target_schema(\"<schema>\"), which is your own schema there"),
    ("does not exist", "a table it reads isn't there: is the upstream asset merged and materialised in Dagster? "
                       "(in a notebook, upstream assets are read from curated, where they are live)"),
    ("No module named", "Dagster runs the pipeline image, which has a fixed set of packages "
                        "(sdk/images/pipeline-base/requirements.txt); ask the platform team before relying on another"),
    ("assets:", "add ::<asset name> to the path, e.g. 'assets/rugby.py::rugby_bars'"),
)


def target_schema(schema: str = "curated") -> str:
    """The schema a pipeline asset writes to: `schema` (curated unless you say otherwise) when Dagster runs it,
    and your own schema when you run the asset in a notebook (run_asset, check, or calling its code), where you
    can't write curated. Read your test output from there: `SELECT * FROM "<you>".table`."""
    m = _bao.mode()
    if m == "pipeline":
        return schema
    if m == "notebook":
        return _bao.identity().sandbox_role
    raise _bao.PlaygroundError(f"target_schema() is for pipeline assets; {m}s write nothing")


class AssetRun(Outcome):
    """What run_asset() returns: an Outcome (ok, summary, error, where, hint, detail), as check() returns."""


def _import(path: Path):
    """Import the asset's module as Dagster does (as part of its package, so `from ..sandbox import ...`
    works), fresh each time so edits are picked up."""
    top = path.parent
    while (top.parent / "__init__.py").exists():
        top = top.parent
    if not (top / "__init__.py").exists():
        raise _bao.PlaygroundError(f"{path} isn't inside a Python package (no __init__.py next to it)")
    root = top.parent
    modname = ".".join(path.relative_to(root).with_suffix("").parts)
    for name in [m for m in sys.modules if m == top.name or m.startswith(top.name + ".")]:
        del sys.modules[name]
    sys.path.insert(0, str(root))
    try:
        importlib.invalidate_caches()
        return importlib.import_module(modname), modname
    finally:
        sys.path.remove(str(root))


def _assets_in(module, modname: str) -> list:
    """The assets defined in this module (not the ones it imports to depend on)."""
    import dagster as dg
    out = []
    for v in vars(module).values():
        if isinstance(v, dg.AssetsDefinition) and v not in out:
            fn = getattr(getattr(getattr(v, "op", None), "compute_fn", None), "decorated_fn", None)
            if fn is None or getattr(fn, "__module__", modname) == modname:
                out.append(v)
    return out


def _cause(err):
    """The innermost error of a Dagster step failure: the exception raised in your code."""
    while getattr(err, "cause", None) is not None:
        err = err.cause
    return err


def run_asset(target, *, partition: str | None = None) -> AssetRun:
    """Materialise a pipeline asset in your kernel as Dagster would, writing to your own schema; returns an
    AssetRun that shows "ok" with its metadata, or the first error, where, and a hint. See the module docstring.

        run_asset("~/projects/pipelines/pipelines/assets/outlets.py")
        run_asset("~/projects/pipelines/pipelines/assets/rugby.py::rugby_bars")    # a file with several assets
        run_asset("~/projects/pipelines/pipelines/assets/rugby.py::rugby_bar_activity", partition="...")
    """
    if _bao.mode() != "notebook":
        raise _bao.PlaygroundError("run_asset runs in a notebook (Dagster runs the merged assets itself)")
    try:
        import dagster as dg
    except ImportError:
        raise _bao.PlaygroundError("Dagster isn't installed in this server yet: restart your server from the "
                                   "JupyterHub control panel to get the current notebook image") from None
    text, _, name = str(target).partition("::")
    name = name or None
    path = Path(text).expanduser().resolve()
    if not path.is_file():
        raise _bao.PlaygroundError(f"No asset file at {path}")
    t0 = time.monotonic()
    label = f"{path.parent.name}/{path.name}" + (f"::{name}" if name else "")
    try:
        module, modname = _import(path)
    except Exception as e:  # noqa: BLE001  (an import error in your code is the answer)
        return AssetRun(**vars(failed("asset", path, label, t0, e, HINTS)))

    def refuse(msg: str) -> AssetRun:
        return AssetRun("asset", label, False, time.monotonic() - t0, error=msg, hints=HINTS)

    found = _assets_in(module, modname)
    names = [a.key.to_user_string() for a in found]
    if not found:
        return refuse(f"no @dg.asset in {path.name}")
    if name is None and len(found) > 1:
        return refuse(f"{path.name} has {len(found)} assets: {', '.join(names)}")
    if name is not None and name not in names:
        return refuse(f"no asset {name!r} in {path.name} (it has {', '.join(names)})")
    asset = found[names.index(name) if name else 0]
    label = f"{path.parent.name}/{path.name}" + (f"::{names[found.index(asset)]}" if len(found) > 1 else "")

    notes = []
    if asset.partitions_def is not None:
        keys = list(asset.partitions_def.get_partition_keys())
        if partition is None:
            partition = keys[-1]
            notes.append(f"partition {partition} (the last of {len(keys)}; pick one with partition=...)")
        elif partition not in keys:
            return refuse(f"no partition {partition!r} (e.g. {', '.join(keys[:3])})")
    elif partition is not None:
        return refuse(f"{asset.key.to_user_string()} isn't partitioned")

    quiet = logging.getLogger("dagster")
    level, quiet.level = quiet.level, logging.CRITICAL
    try:
        # Quiet: a failure comes back in the result (error, line, hint, detail), not as Dagster's log on stderr.
        result = dg.materialize([asset], partition_key=partition, raise_on_error=False,
                                run_config={"loggers": {"console": {"config": {"log_level": "CRITICAL"}}}})
    except Exception as e:  # noqa: BLE001  (a definition Dagster refuses, before anything runs)
        return AssetRun(**vars(failed("asset", path, label, t0, e, HINTS)))
    finally:
        quiet.level = level
    seconds = time.monotonic() - t0
    schema = _bao.identity().sandbox_role
    if result.success:
        meta = {k: getattr(v, "value", v) for m in result.get_asset_materialization_events()
                for k, v in m.materialization.metadata.items()}
        shown = ", ".join(f"{k}={v}" for k, v in meta.items() if isinstance(v, (int, float, str)) and len(str(v)) < 60)
        summary = f"{asset.key.to_user_string()}: written to your schema {schema!r}" + (f" ({shown})" if shown else "")
        return AssetRun("asset", label, True, seconds, summary="; ".join([summary, *notes]), hints=HINTS)
    failures = result.get_step_failure_events()
    err = _cause(failures[0].step_failure_data.error) if failures else None
    if err is None:
        return refuse("the run failed without a step error (Dagster's own logs have the cause)")
    stack = "".join(err.stack) + (err.message or "")
    return AssetRun("asset", label, False, seconds, error=error_line(err.message or "") or err.cls_name or "failed",
                    where=where_in(stack, path), detail="\n".join([*notes, stack[-6000:]]), hints=HINTS)
