"""Tests for the weigh-ins, against the output of openGym's own code.

The fixture holds the result of addWeighIn in frontend/src/lib/weigh-ins.js
of openGym for each case.
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from aioopengym import _weigh_ins

from . import load_fixture

FIXTURE = json.loads(load_fixture("weigh_ins.json"))


@pytest.mark.parametrize(
    "case", FIXTURE["cases"], ids=[case["name"] for case in FIXTURE["cases"]]
)
def test_add_weigh_in(case: dict[str, Any]) -> None:
    """Test that a weigh-in changes the days like openGym does."""
    hour, minute = map(int, case["time"].split(":"))
    when = datetime.fromisoformat(case["date"]).replace(
        hour=hour, minute=minute, tzinfo=ZoneInfo(FIXTURE["time_zone"])
    )
    with (
        patch.object(_weigh_ins, "_new_reading_id", return_value="NEWID"),
        patch.object(_weigh_ins, "_now_ms", return_value=FIXTURE["now_ms"]),
    ):
        result = _weigh_ins.add_weigh_in(
            case["bodyweight"], case["daily_mode"], case["weight"], when
        )
    assert json.loads(json.dumps(result)) == case["expected"]


def test_input_is_not_changed() -> None:
    """Test that the weigh-ins passed in stay as they were."""
    days = [{"d": "2026-12-13", "w": 80, "t": 1, "ins": [{"id": "a", "w": 80, "t": 1}]}]
    copy = json.loads(json.dumps(days))
    _weigh_ins.add_weigh_in(
        days, "first", 81, datetime(2026, 12, 13, 9, 0, tzinfo=ZoneInfo("UTC"))
    )
    assert days == copy


def test_helpers() -> None:
    """Test the edge cases of the small helpers."""
    # The helpers are private. The public method does not reach these edge cases.
    # pylint: disable=protected-access
    assert _weigh_ins._num("x") == 0
    assert _weigh_ins._num(None) == 0
    assert _weigh_ins._num(float("nan")) == 0
    assert _weigh_ins._num("80.5") == 80.5
    assert _weigh_ins._clean_time("24:00") is None
    assert _weigh_ins._clean_time("7:05") == "07:05"
    assert _weigh_ins._base36(0) == "0"
    assert _weigh_ins._base36(36) == "10"
    reading_id = _weigh_ins._new_reading_id(1797160000000)
    assert len(reading_id) == 9
    assert _weigh_ins._now_ms() > 1797160000000 - 10**13
    assert _weigh_ins._readings_of({"d": "2026-12-13", "w": 0}, ZoneInfo("UTC")) == []
    assert _weigh_ins._daily_value([], "first") is None
