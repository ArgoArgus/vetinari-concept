"""The playground:// fsspec protocol: s3fs with the caller's keys."""

import fsspec

from playground_helpers.fs import PlaygroundFileSystem

from .conftest import BAO


def test_protocol_registered_with_callers_keys(notebook, requests_mock):
    requests_mock.get(f"{BAO}/v1/kv/data/playground/s3/jaco",
                      json={"data": {"data": {"access_key_id": "AK", "secret_access_key": "SK"}}})
    fs = fsspec.filesystem("playground", skip_instance_cache=True)
    assert isinstance(fs, PlaygroundFileSystem)
    assert (fs.key, fs.secret) == ("AK", "SK")
    assert fs.client_kwargs["endpoint_url"].startswith("http://")
    fs2, path = fsspec.core.url_to_fs("playground://user-jaco/uploads/a.csv")
    assert isinstance(fs2, PlaygroundFileSystem) and path == "user-jaco/uploads/a.csv"
    assert fs.unstrip_protocol("team/x.csv") == "playground://team/x.csv"
    assert PlaygroundFileSystem._strip_protocol("playground://team/") == "team"
