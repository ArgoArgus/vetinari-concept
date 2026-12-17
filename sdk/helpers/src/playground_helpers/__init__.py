"""Data Playground helpers.

Works the same in a notebook, a Dagster run and a marimo app; the mode is
detected from the environment (see `mode()`):

    from playground_helpers import source_creds, sandbox_url, s3_setup, llm_chat

    stations = pd.read_sql("SELECT * FROM public.stations LIMIT 10", source_creds("transit").url)
    con = s3_setup(duckdb.connect())
    s3_setup(con, store="partner")          # a registered outside bucket
    llm_chat("Classify this comment: ...", max_tokens=16)

No function takes a password: each reads the caller's own credentials from
OpenBao, and OpenBao's policies decide what the caller may read.
"""

from . import _postgres_types  # noqa: F401  (registers PostGIS and pgvector column types with SQLAlchemy)
from ._bao import PlaygroundError, identity, mode
from .credentials import (Credentials, clear_cache, list_sources, list_stores, s3_filesystem, s3_setup,
                          s3_storage_options, sandbox_url, source_creds, store_path, tenant_path)
from .maps import Basemap, VectorTiles, basemap, tile_servers, vector_tiles
from .llm import llm_chat, llm_client, llm_endpoints
from .apps import AppRun, run_as_app
from .pipelines import AssetRun, run_asset, target_schema
from ._checks import Outcome, check
from ._describe import Description, describe
from ._deliver import Delivered, deliver, update_projects

__all__ = [
    "AppRun",
    "AssetRun",
    "Outcome",
    "check",
    "describe",
    "deliver",
    "Delivered",
    "update_projects",
    "Description",
    "Basemap",
    "basemap",
    "Credentials",
    "PlaygroundError",
    "clear_cache",
    "identity",
    "list_sources",
    "list_stores",
    "llm_chat",
    "llm_client",
    "llm_endpoints",
    "mode",
    "run_as_app",
    "run_asset",
    "s3_filesystem",
    "s3_setup",
    "s3_storage_options",
    "sandbox_url",
    "source_creds",
    "store_path",
    "target_schema",
    "tenant_path",
    "tile_servers",
    "vector_tiles",
    "VectorTiles",
]
