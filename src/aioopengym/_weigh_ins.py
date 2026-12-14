"""Weigh-ins of an openGym profile, as openGym stores them.

This follows frontend/src/lib/weigh-ins.js of openGym. The profile keeps one
entry per day, ``{d, w, t}``, with the readings of the day in ``ins`` and the
removed readings in ``gone``. ``w`` is the daily value that the "Daily value"
setting (``bwDaily``) picks from the readings, and ``t`` is the latest edit
in milliseconds. Every device merges the days by these stamps, so a write
must keep them right.
"""

from __future__ import annotations

import copy
from datetime import datetime, tzinfo
import math
import re
import secrets
import string
from typing import Any

DAILY_MODES = ("first", "avg", "last")
LEGACY_ID = "0"
_TIME = re.compile(r"^(\d{1,2}):(\d{2})")
_BASE36 = string.digits + string.ascii_lowercase

type Entry = dict[str, Any]


def _num(value: Any) -> float:
    """Return a number like JavaScript's ``Number(v) || 0``."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    if math.isnan(number) or math.isinf(number):
        return 0
    # Keep whole numbers whole, so a stamp stays 1797155969000, not ...000.0.
    return int(number) if number.is_integer() else number


def _js_round(value: float, digits: int) -> float:
    """Round half up, like JavaScript's ``Math.round``."""
    factor = 10**digits
    return _num(math.floor(value * factor + 0.5) / factor)


def _clean_time(value: Any) -> str | None:
    """Return a clean ``HH:MM``, or None."""
    match = _TIME.match(str(value if value is not None else "").strip())
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        return None
    return f"{int(match[1]):02d}:{match[2]}"


def _base36(number: int) -> str:
    digits = ""
    while True:
        number, rest = divmod(number, 36)
        digits = _BASE36[rest] + digits
        if not number:
            return digits


def _new_reading_id(now_ms: int) -> str:
    """Return a new reading ID: short, random, unique enough within a day."""
    return "".join(secrets.choice(_BASE36) for _ in range(6)) + _base36(now_ms)[-3:]


def _now_ms() -> int:
    return int(datetime.now().timestamp() * 1000)  # noqa: DTZ005


def _by_time(reading: Entry) -> tuple[str, float]:
    # A reading without a time goes first, then by when it was entered.
    return (reading.get("at") or "", _num(reading.get("t")))


def _clean_reading(reading: Any) -> Entry | None:
    if (
        not isinstance(reading, dict)
        or reading.get("id") is None
        or not _num(reading.get("w")) > 0
    ):
        return None
    out = {
        **reading,
        "id": str(reading["id"]),
        "at": _clean_time(reading.get("at")),
        "w": _num(reading["w"]),
    }
    if out.get("t") is not None:
        out["t"] = _num(out["t"])
    return out


def _readings_of(entry: Entry, tz: tzinfo) -> list[Entry]:
    """Return the readings of a day, sorted by time.

    A day from before readings existed is one reading with ID "0". Its time
    is the moment it was typed, when that was on its own day.
    """
    if isinstance(entry.get("ins"), list):
        readings = [r for r in map(_clean_reading, entry["ins"]) if r]
        return sorted(readings, key=_by_time)
    if not _num(entry.get("w")) > 0:
        return []
    stamp = _num(entry.get("t"))
    at = None
    if stamp > 0:
        moment = datetime.fromtimestamp(stamp / 1000, tz)
        if moment.date().isoformat() == entry.get("d"):
            at = moment.strftime("%H:%M")
    reading: Entry = {"id": LEGACY_ID, "at": at, "w": _num(entry["w"]), "t": stamp}
    if entry.get("src"):
        reading["src"] = entry["src"]
    return [reading]


def _daily_value(readings: list[Entry], mode: str) -> float | None:
    """Return the value of a day: the first, the average or the last reading."""
    weights = [_num(r.get("w")) for r in readings if _num(r.get("w")) > 0]
    if not weights:
        return None
    if mode == "last":
        return weights[-1]
    if mode == "avg":
        return _js_round(sum(weights) / len(weights), 2)
    return weights[0]


def _stamp_of(entry: Entry) -> float:
    """Return the latest stamp that the readings and removals of a day explain."""
    stamps = [_num(r.get("t")) for r in entry.get("ins") or [] if isinstance(r, dict)]
    if isinstance(gone := entry.get("gone"), dict):
        stamps.extend(_num(value) for value in gone.values())
    return max(stamps, default=0)


def _absorb_legacy_edit(entry: Entry, mode: str, tz: tzinfo) -> None:
    """Take in the edit of an older app version, which edits ``w`` in place.

    Such an edit moved ``t`` past what the readings explain. The new weight
    goes to the reading that the daily value comes from.
    """
    if not isinstance(entry.get("ins"), list) or not entry["ins"]:
        return
    stamp, edited = _stamp_of(entry), _num(entry.get("t"))
    if edited == stamp or not _num(entry.get("w")) > 0:
        return
    readings = _readings_of(entry, tz)
    if not readings or _num(entry["w"]) == _daily_value(readings, mode):
        return
    pick = readings[-1] if mode == "last" else readings[0]
    reading = next(
        r
        for r in entry["ins"]
        if isinstance(r, dict) and str(r.get("id")) == pick["id"]
    )
    reading["w"] = _js_round(_num(entry["w"]), 1)
    reading["t"] = max(edited, stamp + 1)
    if entry.get("src"):
        reading["src"] = entry["src"]
    else:
        reading.pop("src", None)
    entry["t"] = reading["t"]


def _settle_day(entry: Entry, mode: str) -> None:
    """Bring the daily value, the stamp and the source in line with the readings."""
    gone: Entry = entry["gone"] if isinstance(entry.get("gone"), dict) else {}
    readings = [
        r
        for r in map(_clean_reading, entry["ins"])
        if r
        and not (
            _num(gone.get(r["id"])) > 0 and _num(gone[r["id"]]) >= _num(r.get("t"))
        )
    ]
    # One ID once: the later edit of it.
    latest: dict[str, Entry] = {}
    for reading in sorted(readings, key=_by_time):
        current = latest.get(reading["id"])
        if current is None or _num(reading.get("t")) > _num(current.get("t")):
            latest[reading["id"]] = reading
    entry["ins"] = sorted(latest.values(), key=_by_time)
    if isinstance(entry.get("gone"), dict):
        entry["gone"] = {k: v for k, v in entry["gone"].items() if _num(v) > 0}
        if not entry["gone"]:
            del entry["gone"]
    entry["w"] = _daily_value(entry["ins"], mode)
    untimed = any(r.get("t") is None for r in entry["ins"])
    entry["t"] = max(_stamp_of(entry), _num(entry.get("t")) if untimed else 0)
    # A day keeps a source only when every reading has one. The reading that
    # this client adds has none.
    entry.pop("src", None)


def add_weigh_in(
    bodyweight: list[Any], daily_mode: Any, weight: float, when: datetime
) -> list[Any]:
    """Return the weigh-ins with a new reading at a local date and time.

    A reading at the same time on that day is corrected instead, unless it
    came from a health app or a file. ``when`` must carry its time zone.
    """
    mode = daily_mode if daily_mode in DAILY_MODES else "first"
    tz = when.tzinfo
    assert tz is not None  # noqa: S101
    days = copy.deepcopy(bodyweight)
    now_ms = _now_ms()
    reading: Entry = {
        "id": _new_reading_id(now_ms),
        "at": when.strftime("%H:%M"),
        "w": _js_round(weight, 1),
        "t": now_ms,
    }
    day_iso = when.date().isoformat()
    day = next((e for e in days if isinstance(e, dict) and e.get("d") == day_iso), None)
    if day is None:
        days.append(
            {"d": day_iso, "w": reading["w"], "t": reading["t"], "ins": [reading]}
        )
    else:
        _absorb_legacy_edit(day, mode, tz)
        if not isinstance(day.get("ins"), list):
            day["ins"] = _readings_of(day, tz)
            day.pop("src", None)
        same = next(
            (
                r
                for r in day["ins"]
                if isinstance(r, dict)
                and not r.get("src")
                and _clean_time(r.get("at")) == reading["at"]
            ),
            None,
        )
        if same is not None:
            same.update({**reading, "id": same["id"]})
            same.pop("sid", None)
        else:
            day["ins"].append(reading)
        day["t"] = max(_num(day.get("t")), reading["t"])
        _settle_day(day, mode)
    return sorted(days, key=lambda e: e.get("d", "") if isinstance(e, dict) else "")
