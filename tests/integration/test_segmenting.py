import pytest
from bson.int64 import Int64

from .conftest import assert_copied_exactly


def segment_doc_counts(state, coll):
    return [s.get("loadDocuments", 0) for s in state.segments.find({"collection": coll})]


def test_math_segments_cover_sparse_int_ids(src_db, tgt_db, run_mm3k):
    src_db.int_sparse.insert_many([{"_id": i, "pad": "x" * 200} for i in range(1, 5001)])
    src_db.int_sparse.insert_one({"_id": 2 ** 31 - 1, "pad": "x" * 200})
    result = run_mm3k("--math-segments", "--chunk-gb-target", "0.0002")
    assert not result.hung and result.returncode == 0, result
    assert_copied_exactly(src_db.int_sparse, tgt_db.int_sparse)


@pytest.mark.xfail(reason="#15: math segments split the key range, not the documents, so one segment gets almost everything")
def test_math_segments_are_balanced_on_sparse_ids(src_db, state, run_mm3k):
    src_db.int_sparse.insert_many([{"_id": i, "pad": "x" * 200} for i in range(1, 5001)])
    src_db.int_sparse.insert_one({"_id": 2 ** 31 - 1, "pad": "x" * 200})
    result = run_mm3k("--math-segments", "--chunk-gb-target", "0.0002")
    assert not result.hung and result.returncode == 0, result
    counts = segment_doc_counts(state, "int_sparse")
    assert len(counts) >= 4
    assert max(counts) <= 0.5 * sum(counts), f"one segment holds {max(counts)} of {sum(counts)} docs: {counts}"


@pytest.mark.xfail(reason="#22: --math-segments rejects long-only _id collections")
def test_math_segments_support_long_ids(src_db, tgt_db, run_mm3k):
    src_db.longs.insert_many([{"_id": Int64(i), "pad": "x" * 200} for i in range(1, 3001)])
    result = run_mm3k("--math-segments", "--chunk-gb-target", "0.0002", "--verbose")
    assert not result.hung and result.returncode == 0, result
    assert_copied_exactly(src_db.longs, tgt_db.longs)
    assert "math segmenting not allowed" not in result.output
