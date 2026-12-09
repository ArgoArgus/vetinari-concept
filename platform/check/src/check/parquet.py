"""Just enough Parquet to read a file's GeoParquet metadata (no pyarrow, whose
wheels need a system libstdc++ that minimal hosts may lack)."""

from __future__ import annotations

import json


def geo_metadata(data: bytes) -> dict:
    """The `geo` key-value metadata of a Parquet file, as a dict.

    The footer (Thrift) stores key-value metadata as plain strings, so the
    GeoParquet JSON appears verbatim; it starts at the '{' before its
    "primary_column" key.
    """
    if data[:4] != b"PAR1" or data[-4:] != b"PAR1":
        raise ValueError("not a Parquet file")
    size = int.from_bytes(data[-8:-4], "little")
    footer = data[-8 - size:-8]
    key = footer.find(b'"primary_column"')
    if key < 0:
        raise ValueError("no GeoParquet metadata (no 'geo' key)")
    start = footer.rfind(b"{", 0, key)
    obj, _ = json.JSONDecoder().raw_decode(footer[start:].decode("utf-8", "replace"))
    return obj
