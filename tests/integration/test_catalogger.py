"""Run mm3k's catalogger against the real source server, without the prefix-filtering wrapper.

This checks that listing databases works on the server (it failed on DocumentDB elastic
clusters with the listDatabases nameOnly/filter options), and that the system databases the
server returns are skipped. The catalogger only reads from the source; it writes to the
test state database on the target.
"""
import time

import mm3k

from .conftest import PREFIX, STATE_DB


def _app_config():
    return {"mm3kDatabase": STATE_DB, "verboseLogging": False, "startTime": time.time()}


def test_catalogger_lists_real_databases(source, target, state):
    db_a, db_b = PREFIX + "cat_a", PREFIX + "cat_b"
    source[db_a].c1.insert_one({"_id": 1})
    source[db_a].c2.insert_one({"_id": 1})
    source[db_b].c3.insert_one({"_id": 1})

    mm3k.catalogger(_app_config(), source, target)

    catalogued = {(c["database"], c["collection"]) for c in state.collections.find()}
    ours = {ns for ns in catalogued if ns[0].startswith(PREFIX)}
    assert ours == {(db_a, "c1"), (db_a, "c2"), (db_b, "c3")}

    databases = {db for db, _ in catalogued}
    assert not databases & set(mm3k.SYSTEM_DATABASES), f"system databases catalogued: {databases}"
    assert STATE_DB not in databases

    process = state.process.find_one({"type": "CATALOGGER"})
    assert process["status"] == "COMPLETED"


def test_server_returns_what_catalogger_expects(source):
    # documents the server contract mm3k relies on: list_databases() works and yields dicts with "name"
    source[PREFIX + "cat_probe"].c.insert_one({"_id": 1})
    names = [d["name"] for d in source.list_databases()]
    assert PREFIX + "cat_probe" in names
