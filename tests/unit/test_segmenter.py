"""Unit tests for segmentCollectionOldSchool and segmentCollectionUsingMaths, using in-memory fakes."""
import pytest
from bson import ObjectId

import mm3k
from .fakes import FakeClient, app_config


def collection_meta(ids, docs_per_chunk, avg_obj_size=100, num_documents=None, id_type="int"):
    return {
        "database": "db",
        "collection": "coll",
        "numDocuments": len(ids) if num_documents is None else num_documents,
        "avgObjSize": avg_obj_size,
        "docsPerChunk": docs_per_chunk,
        "size": len(ids) * avg_obj_size,
        "minId": min(ids) if ids else None,
        "maxId": max(ids) if ids else None,
        "minIdType": id_type,
        "maxIdType": id_type,
    }


def run_old_school(ids, docs_per_chunk, **kw):
    source = FakeClient()
    source["db"]["coll"].insert_many([{"_id": i} for i in ids])
    target = FakeClient()
    meta = collection_meta(ids, docs_per_chunk, **kw)
    n = mm3k.segmentCollectionOldSchool(app_config(), meta, source, target["mm3k-state"], 0, target)
    return n, target["mm3k-state"]["segments"].docs


def run_maths(meta, chunk_gb):
    target = FakeClient()
    n = mm3k.segmentCollectionUsingMaths(app_config(chunkGbTarget=chunk_gb), meta, FakeClient(), target["mm3k-state"], 0, target)
    return n, sorted(target["mm3k-state"]["segments"].docs, key=lambda s: s["segment"])


def ids_covered(segments, ids):
    """Apply the exact range query loadSegment uses to each segment."""
    covered = []
    for s in segments:
        lo_ok = (lambda i: i >= s["minId"]) if s["segment"] == 1 else (lambda i: i > s["minId"])
        covered += [i for i in ids if lo_ok(i) and i <= s["maxId"]]
    return covered


@pytest.mark.parametrize("num_docs,docs_per_chunk", [(1, 100), (99, 100), (100, 100), (1000, 100), (1234, 100), (1000, 1)])
def test_old_school_segments_cover_every_document_exactly_once(num_docs, docs_per_chunk):
    ids = list(range(num_docs))
    n, segments = run_old_school(ids, docs_per_chunk)
    assert n == len(segments)
    assert sorted(ids_covered(segments, ids)) == ids


def test_old_school_segments_are_contiguous():
    _, segments = run_old_school(list(range(1000)), 100)
    segments.sort(key=lambda s: s["segment"])
    for prev, nxt in zip(segments, segments[1:]):
        assert nxt["minId"] == prev["maxId"]


@pytest.mark.xfail(raises=ZeroDivisionError, reason="#2: avgObjSize > chunk target gives docsPerChunk=0 and a ZeroDivisionError")
def test_old_school_handles_docs_larger_than_chunk_target():
    # 10 MB documents with --chunk-gb-target 0.005 -> int(0.005 * 1024**3 / 10485760) == 0
    docs_per_chunk = int(0.005 * 1024 ** 3 / 10485760)
    assert docs_per_chunk == 0
    ids = list(range(30))
    _, segments = run_old_school(ids, docs_per_chunk, avg_obj_size=10485760)
    assert sorted(ids_covered(segments, ids)) == ids


@pytest.mark.xfail(raises=ZeroDivisionError, reason="#2: progress math divides by (numDocuments - docsPerChunk)")
def test_old_school_progress_math_when_count_equals_docs_per_chunk():
    # collStats count can lag the real count, so numDocuments == docsPerChunk while a boundary still exists
    ids = list(range(1000))
    _, segments = run_old_school(ids, 500, num_documents=500)
    assert sorted(ids_covered(segments, ids)) == ids


def test_math_segments_int_cover_full_range():
    meta = collection_meta(list(range(1, 10001)), 1000, avg_obj_size=1024 ** 2)  # 10000 MiB -> many segments
    n, segments = run_maths(meta, chunk_gb=1)
    assert n == len(segments) > 1
    assert segments[0]["minId"] == 1 and segments[-1]["maxId"] == 10000
    for prev, nxt in zip(segments, segments[1:]):
        assert nxt["minId"] == prev["maxId"]
    ids = list(range(1, 10001))
    assert sorted(ids_covered(segments, ids)) == ids


def test_math_segments_objectid_cover_full_range():
    lo, hi = ObjectId("5f0000000000000000000001"), ObjectId("6a0000000000000000000fff")
    meta = collection_meta([lo, hi], 1000, avg_obj_size=1024 ** 3, id_type="objectId")  # 2 GiB, 0.3 GiB chunks
    _, segments = run_maths(meta, chunk_gb=0.3)
    assert segments[0]["minId"] == lo and segments[-1]["maxId"] == hi
    for prev, nxt in zip(segments, segments[1:]):
        assert nxt["minId"] == prev["maxId"]


@pytest.mark.xfail(reason="#23: int(idDiff / n) uses float division on 96-bit ObjectId integers")
def test_math_segments_objectid_increment_is_exact():
    lo, hi = ObjectId("5f0000000000000000000001"), ObjectId("6a0000000000000000000fff")
    meta = collection_meta([lo, hi], 1000, avg_obj_size=1024 ** 3, id_type="objectId")
    n_calculated = int(meta["size"] / (0.3 * (1024 ** 3))) + 1
    _, segments = run_maths(meta, chunk_gb=0.3)
    expected_inc = (int(str(hi), 16) - int(str(lo), 16)) // n_calculated
    first = segments[0]
    assert int(str(first["maxId"]), 16) - int(str(first["minId"]), 16) == expected_inc


def test_segment_load_order_is_van_der_corput():
    assert [mm3k.segmentLoadOrder(n) for n in range(1, 8)] == [0.5, 0.25, 0.75, 0.125, 0.625, 0.375, 0.875]


def test_segment_load_order_values_are_unique():
    orders = [mm3k.segmentLoadOrder(n) for n in range(1, 10001)]
    assert len(set(orders)) == len(orders)
    assert all(0 < o < 1 for o in orders)


def test_load_order_spreads_claims_across_the_keyspace():
    # loaders claim in ascending loadOrder; the first 4 claims out of 16 segments should be
    # a quarter of the keyspace apart, not 4 adjacent segments
    claimed = sorted(range(1, 17), key=mm3k.segmentLoadOrder)[:4]
    assert sorted(claimed) == [4, 8, 12, 16]


def test_old_school_segments_have_load_order():
    _, segments = run_old_school(list(range(1000)), 100)
    assert len(segments) > 1
    for s in segments:
        assert s["loadOrder"] == mm3k.segmentLoadOrder(s["segment"])


@pytest.mark.parametrize("chunk_gb", [1, 100000])  # many segments, and a single segment
def test_math_segments_have_load_order(chunk_gb):
    meta = collection_meta(list(range(1, 10001)), 1000, avg_obj_size=1024 ** 2)
    _, segments = run_maths(meta, chunk_gb=chunk_gb)
    for s in segments:
        assert s["loadOrder"] == mm3k.segmentLoadOrder(s["segment"])
