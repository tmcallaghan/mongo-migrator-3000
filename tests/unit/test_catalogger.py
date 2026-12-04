import pytest

import mm3k
from .fakes import FakeClient, app_config


def catalogue(databases):
    source = FakeClient(databases)
    target = FakeClient()
    mm3k.catalogger(app_config(), source, target)
    return sorted((c["database"], c["collection"]) for c in target["mm3k-state"]["collections"].docs)


def test_user_collections_are_catalogued():
    got = catalogue({"app": [{"name": "users", "type": "collection"}, {"name": "orders", "type": "collection"}]})
    assert got == [("app", "orders"), ("app", "users")]


def test_mm3k_state_database_is_skipped():
    got = catalogue({"app": [{"name": "users", "type": "collection"}],
                     "mm3k-state": [{"name": "segments", "type": "collection"}]})
    assert got == [("app", "users")]


def test_system_databases_are_skipped():
    got = catalogue({"admin": [{"name": "system.users", "type": "collection"}],
                     "config": [{"name": "system.sessions", "type": "collection"}],
                     "local": [{"name": "oplog.rs", "type": "collection"}],
                     "system": [{"name": "things", "type": "collection"}],
                     "app": [{"name": "users", "type": "collection"}]})
    assert got == [("app", "users")]


def test_system_database_match_is_exact():
    # only the exact names are skipped, not user databases that merely start with them
    got = catalogue({"admin": [{"name": "system.users", "type": "collection"}],
                     "admin_app": [{"name": "users", "type": "collection"}],
                     "localdata": [{"name": "users", "type": "collection"}],
                     "configs": [{"name": "users", "type": "collection"}]})
    assert got == [("admin_app", "users"), ("configs", "users"), ("localdata", "users")]


def test_all_user_databases_are_catalogued():
    got = catalogue({"db1": [{"name": "a", "type": "collection"}],
                     "db2": [{"name": "b", "type": "collection"}, {"name": "c", "type": "collection"}],
                     "db3": [{"name": "d", "type": "collection"}]})
    assert got == [("db1", "a"), ("db2", "b"), ("db2", "c"), ("db3", "d")]


@pytest.mark.xfail(reason="#3: system.* collections are catalogued")
def test_system_collections_are_skipped():
    got = catalogue({"app": [{"name": "users", "type": "collection"}, {"name": "system.views", "type": "collection"}]})
    assert got == [("app", "users")]


@pytest.mark.xfail(reason="#3: views are catalogued as data (and crash the inspector, #2)")
def test_views_are_not_catalogued_as_data():
    got = catalogue({"app": [{"name": "users", "type": "collection"},
                             {"name": "users_view", "type": "view", "options": {"viewOn": "users", "pipeline": []}}]})
    assert got == [("app", "users")]
