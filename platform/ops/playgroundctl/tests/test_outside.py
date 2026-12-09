"""The commands printed for a login OpenBao has lost: everything but the secret, so they can be pasted."""

from playgroundctl.outside import readd_command


def test_a_source_command_carries_only_non_default_options():
    pg = {"kind": "postgres", "host": "db.example", "port": 5432, "database": "dw", "username": "reader",
          "sslmode": "require"}
    assert readd_command("source", "warehouse", pg) == \
        "task ctl -- add-source warehouse --host db.example --database dw --user reader"
    my = {**pg, "kind": "mysql", "port": 3307, "sslmode": "disable"}
    assert readd_command("source", "crm", my) == ("task ctl -- add-source crm --host db.example --database dw "
                                                  "--user reader --kind mysql --port 3307 --sslmode disable")


def test_a_store_command_asks_for_the_key():
    s = {"bucket": "exports", "endpoint": "https://s3.example", "prefix": "daily"}
    assert readd_command("store", "partner", s) == ("task ctl -- add-store partner --bucket exports "
                                                    "--endpoint https://s3.example --prefix daily --access-key-id <key id>")
