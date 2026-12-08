"""Pass/fail lines in the same style as the shell verify scripts."""

from __future__ import annotations

import traceback


class Report:
    def __init__(self) -> None:
        self.failed = 0

    def section(self, title: str) -> None:
        print(title, flush=True)

    def ok(self, msg: str) -> None:
        print(f"  ok    {msg}", flush=True)

    def skip(self, msg: str) -> None:
        """A check that can't run because something it needs is missing (reported once, as a failure, elsewhere)."""
        print(f"  skip  {msg}", flush=True)

    def bad(self, msg: str) -> None:
        print(f"  FAIL  {msg}", flush=True)
        self.failed += 1

    def expect(self, name: str, expected, actual) -> bool:
        if actual == expected:
            self.ok(f"{name} ({actual})")
            return True
        self.bad(f"{name}: expected {expected!r}, got {actual!r}")
        return False

    def true(self, name: str, cond: bool, detail: str = "") -> bool:
        (self.ok if cond else self.bad)(f"{name}{f' ({detail})' if detail else ''}")
        return cond

    def run(self, name: str, fn):
        """Run fn(); a raised exception is a failure with its last line."""
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - a check, report and go on
            self.bad(f"{name}: {type(e).__name__}: {str(e).strip().splitlines()[-1][:300] if str(e).strip() else ''}")
            if __import__("os").environ.get("CHECK_DEBUG"):
                traceback.print_exc()
            return None
