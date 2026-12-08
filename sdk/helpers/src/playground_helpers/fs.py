"""`playground://<bucket>/<key>`: the platform's buckets as an fsspec
filesystem that brings its own credentials.

    pd.read_csv("playground://user-jaco/uploads/sales.csv")
    pd.read_excel("playground://team/targets.xlsx")
    df.to_parquet("playground://user-jaco/clean/sales.parquet")

It is s3fs against SeaweedFS with the caller's own keys, read from OpenBao
(the same keys as `s3_storage_options()`), so there's nothing to pass and no
key in a config file, a URL or the browser. JupyterLab's bucket panels
(jupyter-fs) use it too. Registered with fsspec as the `playground` protocol
(entry point in pyproject.toml).
"""

from __future__ import annotations

import s3fs

from . import _bao
from .credentials import s3_storage_options


class _AppBuckets:
    """Inside run_as_app(): only the buckets apps can read (curated, team), as on the app server.
    s3fs resolves every path through split_path, so one check covers reads, writes and listings."""

    def split_path(self, path):
        bucket, key, version = super().split_path(path)
        if _bao.as_app() and bucket and bucket not in _bao.APP_BUCKETS:
            raise PermissionError(
                f"bucket {bucket!r}: apps can't read it; an app reads only the {' and '.join(_bao.APP_BUCKETS)} "
                "buckets (run_as_app: this is what the app server would answer)")
        return bucket, key, version


class AppBucketsS3FileSystem(_AppBuckets, s3fs.S3FileSystem):
    """s3_filesystem() inside run_as_app()."""


class PlaygroundFileSystem(_AppBuckets, s3fs.S3FileSystem):
    protocol = ("playground",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **{**s3_storage_options(), **kwargs})

    @classmethod
    def _strip_protocol(cls, path):
        if isinstance(path, list):
            return [cls._strip_protocol(p) for p in path]
        path = str(path)
        if path.startswith("playground://"):
            path = path[len("playground://"):]
        return path.rstrip("/") or path

    def unstrip_protocol(self, name: str) -> str:
        return f"playground://{name}"
