# mm3k tests

There are two kinds of tests:

| Suite | What it needs | Runtime | What it covers |
|---|---|---|---|
| `unit/` | Python only | ~1 s | Segmenter math, catalogger filtering, coordinator start-up, logging, static code checks. Uses in-memory fakes, so no database is needed. |
| `integration/` | A **source** and a **target** cluster | ~10 min | Runs the real `mm3k.py` end to end, then compares every document on the target with the source, byte for byte. |

## 1. Install

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r tests/requirements.txt
```

## 2. Run the unit tests (no database needed)

```bash
pytest tests
```

That's it. Without cluster settings, the integration tests are reported as `skipped`.

## 3. Run the integration tests

You need **two separate** MongoDB-compatible clusters: one source and one target. They can be MongoDB or Amazon DocumentDB. They must be different: mm3k writes to the same database names it reads from, so a single cluster would overwrite its own source data. The suite refuses to run if both URIs are the same.

The easiest option is two throwaway local MongoDB servers in Docker:

```bash
docker run -d --name mm3k-src -p 27017:27017 mongo:8
docker run -d --name mm3k-tgt -p 27018:27017 mongo:8
```

Point the tests at the clusters and run:

```bash
export MM3K_TEST_SOURCE_URI="mongodb://localhost:27017/"
export MM3K_TEST_TARGET_URI="mongodb://localhost:27018/"
pytest tests
```

For DocumentDB, use your cluster URIs (for example `mongodb://user:pass@my-src.cluster-xxxx.us-east-1.docdb.amazonaws.com:27017/`). Add `tls=true&tlsCAFile=global-bundle.pem` if TLS is enabled. **Don't commit URIs or passwords.** Keep them in environment variables.

### Is it safe on a shared cluster?

Yes. The tests only create and drop databases whose names start with `mm3ktest_`, and they use `mm3ktest_state` as mm3k's state database (`--mm3k-database`). Nothing else on either cluster is written or dropped. mm3k itself has no namespace filter yet (#26), so the tests start it through `helpers/run_mm3k.py`. That wrapper runs `mm3k.py` unchanged, but hides every database that doesn't start with the prefix (from both `list_databases()` and the `listDatabases` command).

One exception reads more than the test databases: `integration/test_catalogger.py` calls mm3k's catalogger directly, without the wrapper, to check that listing databases works on the real server and that system databases are skipped. It lists every database on the source and the collections in each (names only, no documents) and writes the results only to `mm3ktest_state` on the target.

### Optional settings

| Variable | Default | Meaning |
|---|---|---|
| `MM3K_TEST_DB_PREFIX` | `mm3ktest_` | Prefix for every database the tests create. |
| `MM3K_TEST_TIMEOUT` | `90` | Seconds before a mm3k run counts as hung and is killed. A normal run here takes 15–25 s. |

## 4. Useful commands

```bash
pytest tests/unit                          # unit tests only
pytest tests -m "not integration"          # same thing, by marker
pytest tests -k mixed_type                 # tests whose name matches
pytest tests -v                            # one line per test
pytest tests --runxfail                    # show the real failures behind the known bugs (see below)
```

## 5. Known bugs are marked `xfail`

Each open bug has a test that describes the **correct** behaviour, marked like this:

```python
@pytest.mark.xfail(reason="#1: a segment spanning int..ObjectId matches nothing (type bracketing)")
```

* While the bug exists, the test shows as `XFAIL` and the suite still passes.
* The suite runs with `xfail_strict = true`. Once you fix a bug, its test starts passing and is reported as a **failure** (`XPASS(strict)`). That's your reminder to delete the `xfail` line, so the test guards against the bug coming back.
* `pytest --runxfail` ignores the markers and shows the actual errors.

## 6. Map of tests to issues

| Issue | Test |
|---|---|
| #1 Mixed `_id` types lose data | `integration/test_correctness.py::test_mixed_type_ids_*`, `::test_null_id` |
| #2 Worker exceptions hang the run | `integration/test_correctness.py::test_out_of_range_dates`, `::test_docs_larger_than_chunk_target`, `::test_view_on_source`; `unit/test_segmenter.py::test_old_school_handles_docs_larger_than_chunk_target`, `::test_old_school_progress_math_when_count_equals_docs_per_chunk` |
| #3 Views / system collections catalogued | `unit/test_catalogger.py::test_system_collections_are_skipped`, `::test_views_are_not_catalogued_as_data`, `integration/test_correctness.py::test_view_on_source` |
| #4 Empty collections, options, indexes | `integration/test_correctness.py::test_empty_collection_is_created`, `::test_collection_validator_is_copied`, `::test_secondary_indexes_are_copied` |
| #5 No reconciliation | `integration/test_correctness.py::test_missing_documents_are_reported` |
| #6 Not restartable | `integration/test_robustness.py::test_rerun_over_existing_state` |
| #8 Coordinator start-up race | `unit/test_coordinator.py` |
| #15 Unbalanced math segments | `integration/test_segmenting.py::test_math_segments_are_balanced_on_sparse_ids` |
| #18 Unused imports | `unit/test_code_quality.py::test_no_unused_imports` |
| #20 Log timestamp | `unit/test_logging.py::test_log_timestamp_is_iso8601_utc_with_milliseconds` |
| #22 Long `_id` math segments | `integration/test_segmenting.py::test_math_segments_support_long_ids` |
| #23 Float division in math segments | `unit/test_segmenter.py::test_math_segments_objectid_increment_is_exact` |
| #24 Bare `except` | `unit/test_code_quality.py::test_no_bare_except` |
| #25 Help text | `unit/test_code_quality.py::test_help_text` |

The performance and efficiency issues, #7 (race, not deterministic), #21 (units) and #27 (docs) don't have tests.

Tests without an `xfail` marker cover behaviour that already works and must keep working. Examples: ObjectId, int, string, mixed-numeric and sub-document `_id`s copied byte for byte in both segmenting modes; dotted and dashed namespaces; segment boundaries that are contiguous and cover every document.

## 7. Adding a test

* **Unit:** use the fakes in `unit/fakes.py` (`FakeClient`, `app_config()`) to call a mm3k function directly. See `unit/test_segmenter.py`.
* **Integration:** use the fixtures from `integration/conftest.py`:
  * `src_db` / `tgt_db`: the `mm3ktest_db` database on each cluster.
  * `run_mm3k(*args)`: runs mm3k and returns `returncode`, `hung`, `seconds` and `output`.
  * `assert_copied_exactly(src_coll, tgt_coll)`: byte-level comparison.
  * `state`: mm3k's state database on the target.

  Databases are dropped before and after every test.

  ```python
  def test_something(src_db, tgt_db, run_mm3k):
      src_db.things.insert_many([{"_id": i} for i in range(100)])
      result = run_mm3k("--chunk-gb-target", "0.0001")
      assert not result.hung and result.returncode == 0, result
      assert_copied_exactly(src_db.things, tgt_db.things)
  ```
