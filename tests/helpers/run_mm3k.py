"""Run mm3k.py unchanged, but only let it see databases that start with a prefix.

mm3k.py migrates every database on the source and has no namespace filter yet
(see issue #26). The integration tests use this wrapper so they can run against
a shared cluster without copying anything except their own test databases.

The prefix comes from MM3K_TEST_DB_PREFIX (default "mm3ktest_"). All command-line
arguments are passed straight through to mm3k.py.
"""
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import pymongo  # noqa: E402
import pymongo.database  # noqa: E402

PREFIX = os.environ.get("MM3K_TEST_DB_PREFIX", "mm3ktest_")


def _visible(name):
    return name.startswith(PREFIX)


# MongoClient.list_databases() (what mm3k uses)
_original_list_databases = pymongo.MongoClient.list_databases


def _filtered_list_databases(self, *args, **kwargs):
    return iter([d for d in _original_list_databases(self, *args, **kwargs) if _visible(d["name"])])


pymongo.MongoClient.list_databases = _filtered_list_databases

# the raw listDatabases command, in case mm3k ever uses it again
_original_command = pymongo.database.Database.command


def _filtered_command(self, command, *args, **kwargs):
    result = _original_command(self, command, *args, **kwargs)
    name = command if isinstance(command, str) else next(iter(command))
    if name == "listDatabases":
        result["databases"] = [d for d in result["databases"] if _visible(d["name"])]
    return result


pymongo.database.Database.command = _filtered_command

if __name__ == "__main__":
    import mm3k
    sys.argv[0] = "mm3k.py"
    mm3k.main()
