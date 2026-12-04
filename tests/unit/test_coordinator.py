import datetime as dt
import threading
import time

import pytest

import mm3k
from .fakes import FakeClient, app_config


@pytest.mark.xfail(reason="#8: coordinator declares the migration done if loaders haven't registered yet")
def test_coordinator_waits_until_all_expected_processes_have_registered():
    # Simulates the start-up window: catalogger/inspector/segmenters are done, no loader has registered yet.
    target = FakeClient()
    cfg = app_config(numLoaders=2, numSegmenters=1, feedbackSeconds=0.05)
    process = target["mm3k-state"]["process"]
    for kind in ("CATALOGGER", "INSPECTOR", "SEGMENTER"):
        process.insert_one({"type": kind, "id": 1, "status": "COMPLETED"})

    def run():
        try:
            mm3k.coordinator(cfg, FakeClient(), target)
        except Exception:
            pass

    # coordinator inserts its own status row; back-date startTime so elapsed time is never 0
    t = threading.Thread(target=run, daemon=True)
    t.start()
    time.sleep(0.02)
    target["mm3k-state"]["status"].update_one({"_id": 1}, {"$set": {"startTime": dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=60)}})
    t.join(timeout=1.0)
    assert t.is_alive(), "coordinator finished while 2 loaders had not registered"
