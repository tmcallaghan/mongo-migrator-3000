"""Fixtures for end-to-end tests that run mm3k.py against real clusters.

Required environment:
  MM3K_TEST_SOURCE_URI   source cluster (test data is written here)
  MM3K_TEST_TARGET_URI   target cluster (must be a different cluster/instance)

Optional:
  MM3K_TEST_DB_PREFIX    prefix for every database the tests create (default "mm3ktest_")
  MM3K_TEST_TIMEOUT      seconds before a mm3k run is treated as hung (default 90)

The tests only ever create/drop databases that start with the prefix, plus the
"<prefix>state" mm3k state database on the target.
"""
import hashlib
import os
import subprocess
import sys
import time
import warnings
from dataclasses import dataclass

import pymongo
import pytest
from bson.codec_options import CodecOptions
from bson.raw_bson import RawBSONDocument

warnings.filterwarnings("ignore", "You appear to be connected to a DocumentDB cluster.")

SOURCE_URI = os.environ.get("MM3K_TEST_SOURCE_URI")
TARGET_URI = os.environ.get("MM3K_TEST_TARGET_URI")
PREFIX = os.environ.get("MM3K_TEST_DB_PREFIX", "mm3ktest_")
STATE_DB = PREFIX + "state"
TIMEOUT = int(os.environ.get("MM3K_TEST_TIMEOUT", "90"))
RUNNER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "helpers", "run_mm3k.py")
RAW = CodecOptions(document_class=RawBSONDocument)


def pytest_collection_modifyitems(config, items):
    here = os.path.dirname(os.path.abspath(__file__))
    for item in items:
        if str(item.fspath).startswith(here):
            item.add_marker(pytest.mark.integration)
            if not (SOURCE_URI and TARGET_URI):
                item.add_marker(pytest.mark.skip(reason="set MM3K_TEST_SOURCE_URI and MM3K_TEST_TARGET_URI to run integration tests"))


@pytest.fixture(scope="session")
def source():
    if SOURCE_URI == TARGET_URI:
        pytest.exit("MM3K_TEST_SOURCE_URI and MM3K_TEST_TARGET_URI must point at different clusters: "
                    "mm3k writes to the same database names it reads from", returncode=2)
    client = pymongo.MongoClient(SOURCE_URI, serverSelectionTimeoutMS=10000)
    yield client
    client.close()


@pytest.fixture(scope="session")
def target():
    client = pymongo.MongoClient(TARGET_URI, serverSelectionTimeoutMS=10000)
    yield client
    client.close()


def _drop_test_databases(source, target):
    for client in (source, target):
        for name in client.list_database_names():
            if name.startswith(PREFIX):
                client.drop_database(name)


@pytest.fixture(autouse=True)
def clean(source, target):
    """Every test starts and ends with no test databases and no mm3k state."""
    _drop_test_databases(source, target)
    yield
    _drop_test_databases(source, target)


@pytest.fixture
def src_db(source):
    return source[PREFIX + "db"]


@pytest.fixture
def tgt_db(target):
    return target[PREFIX + "db"]


@pytest.fixture
def state(target):
    return target[STATE_DB]


@dataclass
class RunResult:
    returncode: int  # None if the run hung and was killed
    hung: bool
    seconds: float
    output: str

    @property
    def reported_complete(self):
        return "migration complete" in self.output

    def __str__(self):
        tail = "\n".join(self.output.splitlines()[-30:])
        return f"returncode={self.returncode} hung={self.hung} seconds={self.seconds:.0f}\n--- last 30 lines ---\n{tail}"


@pytest.fixture
def run_mm3k(tmp_path):
    """Run mm3k.py (via helpers/run_mm3k.py) to completion or until TIMEOUT. Kills all its processes on timeout."""
    count = [0]

    def run(*args, timeout=TIMEOUT):
        count[0] += 1
        log = tmp_path / f"mm3k-run{count[0]}.log"
        cmd = [sys.executable, "-u", "-W", "ignore", RUNNER,
               "--source-uri", SOURCE_URI, "--target-uri", TARGET_URI,
               "--mm3k-database", STATE_DB,
               "--feedback-seconds", "2", "--num-segmenters", "2", "--num-loaders", "2",
               *args]
        env = dict(os.environ, MM3K_TEST_DB_PREFIX=PREFIX)
        start = time.time()
        with open(log, "w") as out:
            proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, env=env, start_new_session=True)
            try:
                rc, hung = proc.wait(timeout=timeout), False
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, 9)
                proc.wait()
                rc, hung = None, True
        return RunResult(rc, hung, time.time() - start, log.read_text())

    return run


def digest(collection):
    """Order-independent digest of the raw BSON bytes of every document."""
    coll = collection.with_options(codec_options=RAW)
    count, xor, total = 0, 0, 0
    for doc in coll.find():
        h = int.from_bytes(hashlib.md5(doc.raw).digest(), "big")
        count += 1
        xor ^= h
        total = (total + h) % (1 << 128)
    return count, xor, total


def assert_copied_exactly(src_coll, tgt_coll):
    s, t = digest(src_coll), digest(tgt_coll)
    assert t[0] == s[0], f"{src_coll.full_name}: target has {t[0]} docs, source has {s[0]}"
    assert t == s, f"{src_coll.full_name}: same count ({s[0]}) but document bytes differ"
