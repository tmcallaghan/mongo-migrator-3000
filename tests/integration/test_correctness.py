"""End-to-end correctness: data on the target must match the source byte for byte."""
import os

import pytest
from bson import Decimal128, ObjectId
from bson.datetime_ms import DatetimeMS
from bson.int64 import Int64

from .conftest import PREFIX, assert_copied_exactly

TINY_CHUNK = ["--chunk-gb-target", "0.00005"]  # ~53 KB, forces several segments per collection


def load_single_type_collections(source):
    db = source[PREFIX + "db"]
    pad = "lorem ipsum dolor sit amet " * 4
    db.oid.insert_many([{"_id": ObjectId(), "n": i, "pad": pad} for i in range(3000)])
    db.ints.insert_many([{"_id": i, "pad": pad} for i in range(1, 3001)])
    db.strs.insert_many([{"_id": f"key-{i:06d}", "pad": pad} for i in range(3000)])
    db.numeric_mixed.insert_many([{"_id": i if i % 3 == 0 else (Int64(i) if i % 3 == 1 else i + 0.5), "pad": pad}
                                  for i in range(1, 3001)] + [{"_id": 0}, {"_id": 5000}])  # min and max are int
    db.subdoc_ids.insert_many([{"_id": {"a": i, "b": str(i)}, "pad": pad} for i in range(1000)])
    db.types.insert_one({"_id": 1, "dbl": 1.5, "s": "x", "obj": {"a": 1}, "arr": [1, "a", None],
                         "bin": b"\x00\x01", "oid": ObjectId(), "bool": True, "date": DatetimeMS(0),
                         "null": None, "i32": 1, "i64": Int64(1), "dec": Decimal128("1.1")})
    source[PREFIX + "edge-db"]["a.b.c"].insert_many([{"_id": i} for i in range(100)])
    return [db.oid, db.ints, db.strs, db.numeric_mixed, db.subdoc_ids, db.types, source[PREFIX + "edge-db"]["a.b.c"]]


@pytest.mark.parametrize("mode", ["old-school", "math"])
def test_single_type_ids_are_copied_exactly(source, target, run_mm3k, mode):
    colls = load_single_type_collections(source)
    result = run_mm3k(*TINY_CHUNK, *(["--math-segments"] if mode == "math" else []))
    assert not result.hung and result.returncode == 0, result
    for c in colls:
        assert_copied_exactly(c, target[c.database.name][c.name])


@pytest.mark.xfail(reason="#1: a segment spanning int..ObjectId matches nothing (type bracketing)")
def test_mixed_type_ids_single_segment(src_db, tgt_db, run_mm3k):
    src_db.mixed.insert_many([{"_id": i} for i in range(500)] + [{"_id": f"s{i:05d}"} for i in range(500)]
                             + [{"_id": ObjectId()} for _ in range(500)])
    result = run_mm3k()
    assert not result.hung, result
    assert_copied_exactly(src_db.mixed, tgt_db.mixed)


@pytest.mark.xfail(reason="#1: old-school boundary walk stays inside the first _id type")
def test_mixed_type_ids_multi_segment(src_db, tgt_db, run_mm3k):
    src_db.mixed.insert_many([{"_id": i, "pad": "x" * 100} for i in range(1500)]
                             + [{"_id": f"s{i:05d}", "pad": "x" * 100} for i in range(1500)]
                             + [{"_id": ObjectId(), "pad": "x" * 100} for _ in range(1500)])
    result = run_mm3k(*TINY_CHUNK)
    assert not result.hung, result
    assert_copied_exactly(src_db.mixed, tgt_db.mixed)


@pytest.mark.xfail(reason="#1: a single null _id makes minId=None and the whole collection is skipped")
def test_null_id(src_db, tgt_db, run_mm3k):
    src_db.null_id.insert_one({"_id": None})
    src_db.null_id.insert_many([{"x": i} for i in range(1000)])
    result = run_mm3k()
    assert not result.hung, result
    assert_copied_exactly(src_db.null_id, tgt_db.null_id)


@pytest.mark.xfail(reason="#1: --math-segments falls back to old-school, which has the same problem")
def test_mixed_type_ids_math_segments(src_db, tgt_db, run_mm3k):
    src_db.mixed.insert_many([{"_id": i} for i in range(500)] + [{"_id": ObjectId()} for _ in range(500)])
    result = run_mm3k("--math-segments")
    assert not result.hung, result
    assert_copied_exactly(src_db.mixed, tgt_db.mixed)


@pytest.mark.xfail(reason="#5: 'migration complete' and exit 0 even when documents are missing")
def test_missing_documents_are_reported(src_db, tgt_db, run_mm3k):
    # Uses the #1 data loss as the trigger. If #1 is fixed first this test passes trivially; keep it as a guard.
    src_db.mixed.insert_many([{"_id": i} for i in range(500)] + [{"_id": f"s{i:05d}"} for i in range(500)])
    result = run_mm3k()
    assert not result.hung, result
    if tgt_db.mixed.count_documents({}) != src_db.mixed.count_documents({}):
        assert result.returncode != 0, "documents are missing but mm3k exited 0:\n" + str(result)


@pytest.mark.xfail(reason="#2: a BSON date outside Python's datetime range kills the loader and the run hangs")
def test_out_of_range_dates(src_db, tgt_db, run_mm3k):
    src_db.dates.insert_many([{"_id": 1, "d": DatetimeMS(253402300800000)},   # year 10000
                              {"_id": 2, "d": DatetimeMS(-62198755200000)},   # year 0
                              {"_id": 3, "d": DatetimeMS(0)}])
    result = run_mm3k()
    assert not result.hung, result
    assert_copied_exactly(src_db.dates, tgt_db.dates)


@pytest.mark.xfail(reason="#2: avgObjSize > chunk target -> docsPerChunk=0 -> ZeroDivisionError, run hangs")
def test_docs_larger_than_chunk_target(src_db, tgt_db, run_mm3k):
    # 1 MiB docs of random bytes: some servers (open-source DocumentDB) report compressed sizes in collStats,
    # so compressible padding would give an avgObjSize far below the chunk target and never hit the bug
    src_db.bigdocs.insert_many([{"_id": i, "pad": os.urandom(1024 * 1024)} for i in range(5)])
    result = run_mm3k("--chunk-gb-target", "0.0005")  # ~0.5 MiB
    assert not result.hung, result
    assert_copied_exactly(src_db.bigdocs, tgt_db.bigdocs)


@pytest.mark.xfail(reason="#2/#3: collStats on a view fails, the inspector dies and the run hangs")
def test_view_on_source(src_db, tgt_db, run_mm3k):
    src_db.base.insert_many([{"_id": i} for i in range(100)])
    src_db.command("create", "base_view", viewOn="base", pipeline=[])
    result = run_mm3k()
    assert not result.hung, result
    assert_copied_exactly(src_db.base, tgt_db.base)
    views = {c["name"]: c.get("type") for c in tgt_db.list_collections()}
    assert views.get("base_view") in (None, "view"), "view was copied as a regular collection"


@pytest.mark.xfail(reason="#4: empty collections are not created on the target")
def test_empty_collection_is_created(src_db, tgt_db, run_mm3k):
    src_db.create_collection("empty_coll")
    src_db.not_empty.insert_one({"_id": 1})
    result = run_mm3k()
    assert not result.hung and result.returncode == 0, result
    assert "empty_coll" in tgt_db.list_collection_names()


@pytest.mark.xfail(reason="#4: collection options (validator) are not copied")
def test_collection_validator_is_copied(src_db, tgt_db, run_mm3k):
    src_db.create_collection("validated", validator={"$jsonSchema": {"required": ["x"]}})
    src_db.validated.insert_one({"_id": 1, "x": 1})
    result = run_mm3k()
    assert not result.hung and result.returncode == 0, result
    opts = next(tgt_db.list_collections(filter={"name": "validated"}))["options"]
    assert opts.get("validator") == {"$jsonSchema": {"required": ["x"]}}


@pytest.mark.xfail(reason="#4: secondary indexes are not created (README long-term goal)")
def test_secondary_indexes_are_copied(src_db, tgt_db, run_mm3k):
    src_db.indexed.insert_many([{"_id": i, "a": i, "b": -i} for i in range(100)])
    src_db.indexed.create_index("a", unique=True)
    src_db.indexed.create_index([("a", 1), ("b", -1)])
    result = run_mm3k()
    assert not result.hung and result.returncode == 0, result
    src_idx = {k: v["key"] for k, v in src_db.indexed.index_information().items()}
    tgt_idx = {k: v["key"] for k, v in tgt_db.indexed.index_information().items()}
    assert tgt_idx == src_idx
