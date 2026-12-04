import re

import pytest

import mm3k
from .fakes import FakeClient, app_config


@pytest.mark.xfail(reason="#20: isoformat()[:-3] chops the UTC offset instead of the microseconds")
def test_log_timestamp_is_iso8601_utc_with_milliseconds(capsys):
    mm3k.logIt("TEST", 1, "hello", app_config(), FakeClient(), False)
    timestamp = capsys.readouterr().out.split(" | ")[0]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", timestamp), timestamp


def test_log_line_is_persisted_to_state_database():
    target = FakeClient()
    mm3k.logIt("TEST", 7, "hello", app_config(), target, False)
    logged = target["mm3k-state"]["log"].docs
    assert len(logged) == 1
    assert logged[0]["processName"] == "TEST" and logged[0]["processId"] == 7 and logged[0]["message"] == "hello"


def test_verbose_messages_are_not_printed_unless_verbose(capsys):
    mm3k.logIt("TEST", 1, "quiet", app_config(verboseLogging=False), FakeClient(), True)
    assert capsys.readouterr().out == ""
    mm3k.logIt("TEST", 1, "loud", app_config(verboseLogging=True), FakeClient(), True)
    assert "loud" in capsys.readouterr().out
