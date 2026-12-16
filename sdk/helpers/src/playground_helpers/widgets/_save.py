"""save_widget: a widget prototyped in a notebook (a marimo or Jupyter cell) written to a file in
~/projects/widgets, ready for check() and deliver().

    from playground_helpers.widgets import save_widget
    path = save_widget(station_card, "stations/station_card.py")     # ~/projects/widgets/stations/station_card.py
    check(path)                                                       # as the widget server runs it
    deliver([f"widgets/stations/station_card.py"], "Station card widget")

The file is the widget's own source (its decorator too) and what it uses from the notebook: imports for
functions, classes and modules (`from playground_helpers.widgets import Kpi`, `import pandas as pd`), and
plain values written out (a list of choices, a dict of colours). Anything else it uses (a DataFrame made in
another cell, a helper defined in the notebook) is refused with its name: move it into the widget, or save the
helper as a file beside it first.
"""

from __future__ import annotations

import ast
import builtins
import inspect
import textwrap
import types
from pathlib import Path

from ._errors import WidgetError
from ._widget import spec_of

PROJECTS = Path("~/projects")
# Plain values that are written out as they are (repr of these reads back as the same value).
_PLAIN = (str, int, float, bool, type(None), list, tuple, dict, set, frozenset)


def _free_names(tree: ast.AST) -> set[str]:
    """Names the code reads from outside itself (not its arguments, assignments or inner definitions)."""
    used, bound = set(), set()
    for x in ast.walk(tree):
        if isinstance(x, ast.Name):
            (used if isinstance(x.ctx, ast.Load) else bound).add(x.id)
        elif isinstance(x, ast.arg):
            bound.add(x.arg)
        elif isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(x.name)
        elif isinstance(x, (ast.Import, ast.ImportFrom)):
            bound.update((a.asname or a.name).split(".")[0] for a in x.names)
    return used - bound - set(dir(builtins))


def _plain(value, depth: int = 0) -> bool:
    if depth > 6 or not isinstance(value, _PLAIN):
        return False
    if isinstance(value, dict):
        return all(_plain(k, depth + 1) and _plain(v, depth + 1) for k, v in value.items())
    if isinstance(value, (list, tuple, set, frozenset)):
        return all(_plain(v, depth + 1) for v in value)
    return True


# Where the helpers' names are imported from in a widget file: the public packages, not their private modules.
_PUBLIC = ("playground_helpers.widgets", "playground_helpers")


def _importable(name: str, value) -> tuple[str, str] | str | None:
    """(module, "name" or "name as alias") for a `from module import ...`, a whole `import ...` line for a
    module, or None when no import brings back this very value."""
    import importlib

    if isinstance(value, types.ModuleType):
        real = value.__name__
        return f"import {real}" if real == name else f"import {real} as {name}"
    module, qualname = getattr(value, "__module__", None), getattr(value, "__qualname__", None)
    if not module or not qualname or "." in qualname or "<" in qualname or module in ("__main__", "builtins"):
        return None
    candidates = [m for m in _PUBLIC if module.startswith(m.split(".")[0] + ".") or module == m] + [module]
    for m in candidates:
        try:
            if getattr(importlib.import_module(m), qualname, None) is value:
                return m, (qualname if qualname == name else f"{qualname} as {name}")
        except Exception:  # noqa: BLE001  (a notebook's own module, or one that can't be imported here)
            continue
    return None


def widget_source(fn) -> str:
    """The file save_widget writes for a @widget function: imports, plain values, then the function."""
    spec = spec_of(fn)
    try:
        src = textwrap.dedent(inspect.getsource(spec.fn))
    except (OSError, TypeError) as e:
        raise WidgetError(f"can't read the source of {spec.fn.__name__}: define it in a notebook cell (or a file) "
                          f"and run that cell again ({e})") from None
    tree = ast.parse(src)
    glb = getattr(spec.fn, "__globals__", {})
    plain_imports, froms, values, missing = [], {}, [], []
    for name in sorted(_free_names(tree)):
        if name not in glb:
            missing.append(name)
            continue
        value = glb[name]
        found = _importable(name, value)
        if isinstance(found, tuple):
            froms.setdefault(found[0], []).append(found[1])
        elif found:
            plain_imports.append(found)
        elif _plain(value):
            values.append(f"{name} = {value!r}")
        else:
            missing.append(name)
    if missing:
        raise WidgetError(f"{spec.name} uses {', '.join(missing)} from the notebook, which can't go into its file "
                          "as it is: move them into the widget's function, or save them in a helper file beside it "
                          "(widgets/<group>/_<group>.py) and import them from there")
    def line(m: str) -> str:
        return f"from {m} import {', '.join(sorted(froms[m]))}"
    std = sorted(plain_imports) + [line(m) for m in sorted(froms) if not m.startswith("playground_helpers")]
    ours = [line(m) for m in sorted(froms) if m.startswith("playground_helpers")]
    head = f'"""{spec.title}: saved from a notebook with save_widget()."""\n\nfrom __future__ import annotations\n\n'
    parts = [head]
    for block in (std, ours, values):
        if block:
            parts.append("\n".join(block) + "\n\n")
    return "".join(parts) + "\n" + src.rstrip() + "\n"


def save_widget(fn, path: str | Path, *, overwrite: bool = False) -> Path:
    """Write the @widget function `fn` to `path`: relative to ~/projects/widgets (stations/station_card.py), or
    a full path. Refuses to replace an existing file unless overwrite=True. Returns the file's path."""
    path = Path(path).expanduser()
    if not path.is_absolute():
        path = (PROJECTS / "widgets").expanduser() / path
    if path.suffix != ".py" or path.name.startswith("_"):
        raise WidgetError(f"{path.name}: a widget file is <name>.py (files starting with _ are helpers, not widgets)")
    text = widget_source(fn)
    if path.exists() and not overwrite:
        if path.read_text() == text:
            return path
        raise WidgetError(f"{path} exists: save_widget(..., overwrite=True) replaces it")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path
