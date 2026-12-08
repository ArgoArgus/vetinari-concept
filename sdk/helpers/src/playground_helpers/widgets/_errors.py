"""Errors a widget call can end in. Each carries the API error code the widget
server answers with, so a notebook test and the server report the same thing."""

from __future__ import annotations


class WidgetError(Exception):
    """A widget failed in a way its author can fix."""

    code = "widget_error"
    status = 500


class ParamError(WidgetError):
    """A parameter is missing, unknown or the wrong type."""

    code = "param_invalid"
    status = 400


class SourceUnavailable(WidgetError):
    """The widget reads a source or store that isn't registered or can't be reached."""

    code = "source_unavailable"
    status = 503

    def __init__(self, source: str, reason: str = ""):
        self.source = source
        super().__init__(f"Data source {source!r} isn't available" + (f": {reason}" if reason else ""))


class WidgetDataTooLarge(WidgetError):
    """A query or the finished widget is bigger than the limits allow."""

    code = "too_large"
    status = 413
