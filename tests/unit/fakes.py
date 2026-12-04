"""Tiny in-memory stand-ins for pymongo clients, enough to drive mm3k's functions in unit tests."""
import copy


def _cmp_ok(value, op, arg):
    try:
        if op == "$gt":
            return value > arg
        if op == "$gte":
            return value >= arg
        if op == "$lt":
            return value < arg
        if op == "$lte":
            return value <= arg
    except TypeError:
        return False  # different types never match a range (like server type bracketing)
    if op == "$ne":
        return value != arg
    if op == "$in":
        return value in arg
    if op == "$nin":
        return value not in arg
    raise NotImplementedError(op)


def matches(doc, filt):
    for key, cond in (filt or {}).items():
        if key == "$and":
            if not all(matches(doc, f) for f in cond):
                return False
            continue
        value = doc.get(key)
        if isinstance(cond, dict) and cond and all(k.startswith("$") for k in cond):
            if not all(_cmp_ok(value, op, arg) for op, arg in cond.items()):
                return False
        elif value != cond:
            return False
    return True


class FakeCollection:
    def __init__(self, name):
        self.name = name
        self.docs = []

    def insert_one(self, doc):
        self.docs.append(copy.deepcopy(doc))

    def insert_many(self, docs):
        for d in docs:
            self.insert_one(d)

    def update_one(self, filt, update, upsert=False):
        for d in self.docs:
            if matches(d, filt):
                for k, v in update.get("$set", {}).items():
                    d[k] = v
                for k, v in update.get("$inc", {}).items():
                    d[k] = d.get(k, 0) + v
                return

    def _find(self, filt=None, sort=None, skip=0):
        found = [d for d in self.docs if matches(d, filt)]
        for key, direction in reversed(sort or []):
            found.sort(key=lambda d: d.get(key), reverse=direction < 0)
        return found[skip:]

    def find_one(self, filter=None, projection=None, sort=None, skip=0):
        found = self._find(filter, sort, skip)
        return copy.deepcopy(found[0]) if found else None

    def count_documents(self, filt):
        return len(self._find(filt))

    def aggregate(self, pipeline):
        return iter([])


class FakeDatabase:
    def __init__(self, name, collection_infos=None):
        self.name = name
        self._collections = {}
        self._collection_infos = collection_infos or []

    def __getitem__(self, name):
        return self._collections.setdefault(name, FakeCollection(name))

    def list_collections(self):
        return iter(self._collection_infos)


class FakeAdmin:
    def command(self, name, *args, **kwargs):
        # mm3k must list databases with list_databases(): the listDatabases command with a
        # $nin name filter fails on DocumentDB elastic clusters
        raise AssertionError(f"unexpected admin command {name!r}; use list_databases()")


class FakeClient:
    def __init__(self, databases=None):
        """databases: {db_name: [list_collections() entries]}"""
        self.database_names = list((databases or {}).keys())
        self._dbs = {n: FakeDatabase(n, infos) for n, infos in (databases or {}).items()}
        self.admin = FakeAdmin()

    def __getitem__(self, name):
        return self._dbs.setdefault(name, FakeDatabase(name))

    def list_databases(self, *args, **kwargs):
        # like MongoDB: every database, system ones included, with no server-side filtering
        assert not args and not kwargs, "list_databases() should be called without options"
        return iter([{"name": n, "sizeOnDisk": 0, "empty": False} for n in self.database_names])


def app_config(**overrides):
    import time
    cfg = {
        "mm3kDatabase": "mm3k-state",
        "verboseLogging": False,
        "startTime": time.time(),
        "chunkGbTarget": 0.5,
        "chunkBytesTarget": int(0.5 * 1024 ** 3),
        "numWorkCheckSecondsBetween": 0.01,
        "feedbackSeconds": 0.01,
        "mathSegments": False,
        "numLoaders": 2,
        "numSegmenters": 2,
    }
    cfg.update(overrides)
    return cfg
