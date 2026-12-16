"""Widget parameters: what a host page passes as attributes (`location-id="..."`)
and how the server checks and converts them."""

from __future__ import annotations

import datetime as dt
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from ._errors import ParamError

UUID = "uuid"
SCOPE_KIND = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
TYPES = {int: "integer", float: "number", str: "string", bool: "boolean", dt.date: "date", UUID: "uuid"}
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


@dataclass
class Param:
    """One input of a widget.

    - `type`: int, float, str, bool, datetime.date or "uuid" (ids, checked
      and passed on as strings)
    - `example`: a value that renders something; the gallery's preview and
      the checks use it. Required unless there is a default.
    - `lookup(q, limit)`: returns (value, label) rows for a searchable picker,
      as a DataFrame (first two columns) or a list of tuples. It may also take
      keyword arguments named after the widget's other parameters
      (`def pick_sub(q, limit, category=None)`): the picker passes their
      current values, so its options depend on them (a dashboard's
      Subcategory dropdown follows its Category). They arrive converted,
      or as None when not set.
    - `scope`: the scope kind of a value that picks data a tenant may or may
      not see (a kind declared with scope_kind() in the projects repository,
      or a dimension name); tenant renders check it (see _scope.py).
    - `choices`: the values it takes, a list, or {value: label} to show each
      by its label ({7: "Last 7 days", 30: "Last 30 days"}) in pickers and a
      dashboard's dropdowns.
    - `tenant_lookup=True`: for an unscoped param whose lookup keeps to scope()
      itself (it reads only what the tenant's grants allow), so tenants get its
      values; without it, tenants get none from an unscoped lookup.
    """

    type: Any = str
    label: str | None = None
    help: str = ""
    required: bool | None = None
    default: Any = None
    example: Any = None
    choices: list | None = None
    lookup: Callable[[str, int], Any] | None = field(default=None, repr=False)
    pattern: str | None = None
    max_length: int = 200
    scope: str | None = None      # a scope kind (scope_kind()) or dimension: checked against the tenant (_scope.py)
    tenant_lookup: bool = False   # the lookup keeps to scope() itself
    choice_labels: dict | None = field(default=None, repr=False)   # from choices={value: label}

    def __post_init__(self):
        if self.type not in TYPES:
            raise TypeError(f"Param type must be one of int, float, str, bool, date or 'uuid', not {self.type!r}")
        if self.scope is not None and (not SCOPE_KIND.match(str(self.scope)) or self.scope in ("widget", "dataset", "column")):
            raise TypeError(f"Param scope names a scope kind or dimension (lowercase letters, digits, underscores; "
                            f"not widget, dataset or column), not {self.scope!r}")
        if self.required is None:
            self.required = self.default is None
        if self.default is not None:
            self.default = self.coerce(self.default, "default")
        if self.example is None:
            self.example = self.default
        elif self.example is not None:
            self.example = self.coerce(self.example, "example")
        if isinstance(self.choices, dict):
            labels = {self.coerce(k, "choice"): str(v) for k, v in self.choices.items()}
            self.choices, self.choice_labels = list(labels), labels
        elif self.choices is not None:
            self.choices = [self.coerce(c, "choice") for c in self.choices]

    def coerce(self, raw: Any, name: str = "value") -> Any:
        """Convert a raw value (usually a string from a URL) to the declared type."""
        t = self.type
        try:
            if t is bool:
                if isinstance(raw, bool):
                    value = raw
                elif str(raw).strip().lower() in _TRUE:
                    value = True
                elif str(raw).strip().lower() in _FALSE:
                    value = False
                else:
                    raise ValueError("expected true or false")
            elif t is int:
                if isinstance(raw, bool) or (isinstance(raw, float) and not raw.is_integer()):
                    raise ValueError("expected a whole number")
                value = int(str(raw).strip()) if not isinstance(raw, int) else raw
            elif t is float:
                value = float(raw)
            elif t is dt.date:
                value = raw if isinstance(raw, dt.date) else dt.date.fromisoformat(str(raw).strip())
            elif t == UUID:
                value = str(uuid.UUID(str(raw).strip()))
            else:
                value = str(raw)
                if len(value) > self.max_length:
                    raise ValueError(f"longer than {self.max_length} characters")
                if self.pattern and not re.fullmatch(self.pattern, value):
                    raise ValueError(f"doesn't match {self.pattern}")
        except (TypeError, ValueError) as e:
            raise ParamError(f"{name}: {raw!r} is not a valid {TYPES[t]} ({e})") from None
        if self.choices is not None and name != "choice" and value not in self.choices:
            raise ParamError(f"{name}: {value!r} is not one of {self.choices}")
        return value

    def describe(self, name: str) -> dict:
        return {
            "name": name, "type": TYPES[self.type], "label": self.label or name.replace("_", " ").capitalize(),
            "help": self.help, "required": self.required, "default": _plain(self.default),
            "example": _plain(self.example), "choices": [_plain(c) for c in self.choices] if self.choices else None,
            **({"choice_labels": {str(_plain(k)): v for k, v in self.choice_labels.items()}} if self.choice_labels else {}),
            "has_lookup": self.lookup is not None, "attribute": name.replace("_", "-"), "scope": self.scope,
            **({"lookup_params": lookup_params(self.lookup)} if self.lookup is not None and lookup_params(self.lookup)
               else {}),
        }


def lookup_params(fn) -> list[str]:
    """The parameters a lookup takes besides (q, limit): the widget parameters its options depend on."""
    import inspect

    try:
        ps = list(inspect.signature(fn).parameters.values())
    except (TypeError, ValueError):
        return []
    return [p.name for p in ps[2:] if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)]


def _plain(value):
    return value.isoformat() if isinstance(value, dt.date) else value


def coerce_params(params: dict[str, Param], raw: dict[str, Any]) -> dict[str, Any]:
    """Check raw parameters against a widget's declaration: unknown and missing
    ones are errors, the rest are converted. Attribute spelling (location-id) is
    accepted as well as the Python name (station_id)."""
    given = {k.replace("-", "_"): v for k, v in raw.items()}
    unknown = sorted(set(given) - set(params))
    if unknown:
        raise ParamError(f"unknown parameter(s): {', '.join(unknown)}; this widget takes "
                         f"{', '.join(params) or 'none'}")
    out = {}
    for name, p in params.items():
        if name in given and given[name] not in (None, ""):
            out[name] = p.coerce(given[name], name)
        elif p.required:
            raise ParamError(f"missing parameter: {name} (attribute {name.replace('_', '-')!r})")
        else:
            out[name] = p.default
    return out
