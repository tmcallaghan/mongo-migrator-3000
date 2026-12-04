import pytest

from .conftest import assert_copied_exactly


@pytest.mark.xfail(reason="#6: a second run over existing state crashes (DuplicateKeyError/E11000) and hangs")
def test_rerun_over_existing_state(src_db, tgt_db, state, run_mm3k):
    src_db.c.insert_many([{"_id": i} for i in range(1000)])
    first = run_mm3k()
    assert not first.hung and first.returncode == 0, first

    second = run_mm3k()
    # Acceptable outcomes: refuse to start (non-zero exit, nothing changed), or resume/finish correctly.
    assert not second.hung, second
    assert_copied_exactly(src_db.c, tgt_db.c)
    if second.returncode == 0:
        assert state.status.find_one({"_id": 1})["totalDocuments"] == 1000, "catalogue was double-counted"
