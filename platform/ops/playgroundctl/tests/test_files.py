"""The files page's people: each gets their own bucket, team, curated (read-only) and tenants, with their keys."""

from playgroundctl.files import dump

KEYS = {"access_key_id": "AK", "secret_access_key": "SK"}


def test_each_person_sees_their_buckets_and_every_tenants_folder():
    d = dump({"jaco": KEYS})
    user = d["users"][0]
    assert [v["virtual_path"] for v in user["virtual_folders"]] == ["/user-jaco", "/team", "/curated", "/tenants"]
    assert user["permissions"]["/tenants"] == ["*"] and user["permissions"]["/curated"] == ["list", "download"]
    tenants = next(f for f in d["folders"] if f["name"] == "jaco-tenants")
    assert tenants["filesystem"]["s3config"]["bucket"] == "tenants"
    assert tenants["filesystem"]["s3config"]["access_key"] == "AK"          # the person's own keys
