"""sync-tenants' plan: every current tenant gets a schema, a folder and a login reaching only its folder; a login
whose tenant isn't current goes; people's and services' logins are never touched."""

from playgroundctl.cli import user_grants
from playgroundctl.tenant_storage import BUCKET, grants, plan

SUMMIT, HARBOR = "tenant_demo_summit_logistics", "tenant_demo_harbor_foods"


def login(name: str) -> dict:
    return {"name": name, "actions": [f"{a}:{p}" for p, acts in grants(name).items() for a in acts]}


def test_a_tenants_login_reaches_its_own_folder_only():
    # The /* matters: SeaweedFS denies everything to Read:tenants/<name> (tested on 17 December 2026).
    assert grants(SUMMIT) == {f"{BUCKET}/{SUMMIT}/*": ("Read", "List")}


def test_new_tenants_get_a_schema_a_folder_and_a_login():
    p = plan([("demo:summit-logistics", SUMMIT, True), ("demo:harbor-foods", HARBOR, False)],
             {SUMMIT: login(SUMMIT)}, {SUMMIT})
    assert p.schemas == ["demo:harbor-foods"]
    assert p.folders == [HARBOR] and p.logins == [HARBOR] and p.remove == []


def test_a_login_with_other_actions_is_corrected():
    wrong = {"name": SUMMIT, "actions": [f"Read:{BUCKET}", f"List:{BUCKET}"]}     # the whole bucket: every tenant
    p = plan([("demo:summit-logistics", SUMMIT, True)], {SUMMIT: wrong}, {SUMMIT})
    assert p.logins == [SUMMIT]


def test_logins_of_tenants_that_are_not_current_go_and_nothing_else_does():
    identities = {SUMMIT: login(SUMMIT), "tenant_check_a_82c65b": login("tenant_check_a_82c65b"),
                  "jaco": {"name": "jaco", "actions": ["Read:team"]}, "widgets": {"name": "widgets", "actions": []},
                  "admin": {"name": "admin", "actions": ["Admin"]}}
    p = plan([("demo:summit-logistics", SUMMIT, True)], identities, {SUMMIT, "tenant_check_a_82c65b"})
    assert p.remove == ["tenant_check_a_82c65b"]
    assert p.schemas == p.folders == p.logins == []


def test_people_upload_to_every_tenants_folder():
    assert user_grants("jaco")[BUCKET] == ("Read", "Write", "List")
