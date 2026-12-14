"""Models for openGym."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any

from mashumaro import field_options
from mashumaro.mixins.orjson import DataClassORJSONMixin
from mashumaro.types import SerializationStrategy


class MillisecondTimestamp(SerializationStrategy):
    """openGym stores moments as Unix time in milliseconds."""

    def serialize(self, value: datetime) -> int:
        """Serialize a datetime to milliseconds."""
        return int(value.timestamp() * 1000)

    def deserialize(self, value: float) -> datetime:
        """Deserialize milliseconds to a datetime in UTC."""
        return datetime.fromtimestamp(value / 1000, tz=UTC)


class ScopeLevel(StrEnum):
    """What an API token may do with a category."""

    OFF = "off"
    VIEW = "view"
    APPLY = "apply"


class WeightUnit(StrEnum):
    """The weight unit of a profile."""

    KILOGRAMS = "kg"
    POUNDS = "lb"


@dataclass
class TokenScopes(DataClassORJSONMixin):
    """The categories an API token may read or change."""

    workouts: ScopeLevel = ScopeLevel.OFF
    plans: ScopeLevel = ScopeLevel.OFF
    bodyweight: ScopeLevel = ScopeLevel.OFF
    measurements: ScopeLevel = ScopeLevel.OFF
    notes: ScopeLevel = ScopeLevel.OFF


@dataclass
class User(DataClassORJSONMixin):
    """The profile an API token belongs to."""

    user_id: str = field(metadata=field_options(alias="id"))
    name: str


@dataclass
class Token(DataClassORJSONMixin):
    """An API token."""

    token_id: str = field(metadata=field_options(alias="id"))
    name: str
    scopes: TokenScopes
    expires: datetime | None = field(
        default=None,
        metadata=field_options(
            alias="exp", serialization_strategy=MillisecondTimestamp()
        ),
    )


@dataclass
class TokenInfo(DataClassORJSONMixin):
    """The response of the token info route."""

    user: User
    token: Token


@dataclass
class Revision(DataClassORJSONMixin):
    """The revision of a profile. It changes on every write."""

    rev: int


@dataclass
class WeightEntry(DataClassORJSONMixin):
    """The body weight of one day."""

    date: date = field(metadata=field_options(alias="d"))
    weight: float = field(metadata=field_options(alias="w"))


@dataclass
class Workout(DataClassORJSONMixin):
    """A finished workout."""

    date: date = field(metadata=field_options(alias="d"))
    workout_id: str | None = field(default=None, metadata=field_options(alias="id"))
    name: str | None = None
    routine_id: str | None = field(
        default=None, metadata=field_options(alias="routineId")
    )
    start: datetime | None = field(
        default=None,
        metadata=field_options(serialization_strategy=MillisecondTimestamp()),
    )
    end: datetime | None = field(
        default=None,
        metadata=field_options(serialization_strategy=MillisecondTimestamp()),
    )
    volume: float | None = field(default=None, metadata=field_options(alias="vol"))
    personal_records: list[str] = field(
        default_factory=list, metadata=field_options(alias="prs")
    )

    @property
    def duration(self) -> timedelta | None:
        """Return the time between the start and the end of the workout.

        An imported workout without a duration has the same start and end.
        Its duration is unknown, not zero.
        """
        if self.start is None or self.end is None or self.end <= self.start:
            return None
        return self.end - self.start


@dataclass
class Routine(DataClassORJSONMixin):
    """A routine of the plan."""

    routine_id: str = field(metadata=field_options(alias="id"))
    name: str = ""


# The weekday numbers of openGym are those of JavaScript: 0 is Sunday.
SUNDAY = 0
MONDAY = 1
SATURDAY = 6
REST = "rest"


def _weekday(day: date) -> int:
    """Return the openGym weekday number of a date."""
    return (day.weekday() + 1) % 7


@dataclass
class Profile(DataClassORJSONMixin):
    """The part of a profile that an API token may read.

    A list is None when the token may not read its category.
    """

    unit: WeightUnit = WeightUnit.KILOGRAMS
    bodyweight: list[WeightEntry] | None = None
    target_weight: float | None = field(
        default=None, metadata=field_options(alias="targetW")
    )
    workouts: list[Workout] | None = None
    week_start: int = field(default=MONDAY, metadata=field_options(alias="weekStart"))
    routines: list[Routine] | None = None
    # The routine IDs of each weekday, keyed by the openGym weekday number.
    week: dict[str, list[str]] | None = None
    # A routine ID or "rest" for a date, which replaces the weekday plan.
    day_plan: dict[str, str] | None = field(
        default=None, metadata=field_options(alias="dayPlan")
    )
    queue: dict[str, Any] | None = None

    @classmethod
    def __pre_deserialize__(cls, d: dict[Any, Any]) -> dict[Any, Any]:
        """Drop rows without a date or a weight.

        The document syncs between devices, so one bad row from an old app
        version must not hide the rest of the profile.
        """
        for key, required in (("bodyweight", ("d", "w")), ("workouts", ("d",))):
            if isinstance(rows := d.get(key), list):
                d[key] = [
                    row
                    for row in rows
                    if isinstance(row, dict) and all(row.get(k) for k in required)
                ]
        if isinstance(routines := d.get("routines"), list):
            d["routines"] = [
                row for row in routines if isinstance(row, dict) and row.get("id")
            ]
        if isinstance(week := d.get("week"), dict):
            # Older app versions store one routine ID instead of a list.
            d["week"] = {
                day: [ids] if isinstance(ids, str) else ids
                for day, ids in week.items()
                if isinstance(ids, (str, list))
            }
        if isinstance(day_plan := d.get("dayPlan"), dict):
            d["dayPlan"] = {
                day: value for day, value in day_plan.items() if isinstance(value, str)
            }
        return d

    def latest_weight(self, today: date | None = None) -> WeightEntry | None:
        """Return the newest weigh-in, skipping weigh-ins dated after today.

        A device with a wrong clock can log a weigh-in in the future.
        """
        today = today or date.today()  # noqa: DTZ011
        entries = [w for w in self.bodyweight or [] if w.date <= today]
        return max(entries, key=lambda w: w.date, default=None)

    def last_workout(self, today: date | None = None) -> Workout | None:
        """Return the newest workout, skipping workouts dated after today."""
        today = today or date.today()  # noqa: DTZ011
        workouts = [w for w in self.workouts or [] if w.date <= today]
        return max(
            workouts,
            key=lambda w: (
                w.date,
                w.end or w.start or datetime.min.replace(tzinfo=UTC),
            ),
            default=None,
        )

    def workout_count(self, days: int, today: date | None = None) -> int:
        """Return the number of workouts in the last days, today included."""
        today = today or date.today()  # noqa: DTZ011
        first = today - timedelta(days=days - 1)
        return sum(1 for w in self.workouts or [] if first <= w.date <= today)

    @property
    def follows_queue(self) -> bool:
        """Return whether a coach week or a rotation decides the plan.

        The order of the sessions in a queue depends on the workouts done so
        far, so this client does not resolve the plan of such a profile.
        """
        if not isinstance(self.queue, dict) or not isinstance(
            ids := self.queue.get("ids"), list
        ):
            return False
        # openGym ignores a strict queue without a start time.
        if self.queue.get("strict") is True and not (self.queue.get("since") or 0) > 0:
            return False
        routine_ids = {routine.routine_id for routine in self.routines or []}
        return any(routine_id in routine_ids for routine_id in ids)

    def planned_routines(self, day: date) -> list[Routine] | None:
        """Return the routines planned for a day.

        An empty list is a rest day. None means that the plan is unknown: the
        token may not read the plan, or a queue decides it.
        """
        if self.routines is None or self.week is None or self.follows_queue:
            return None
        by_id = {routine.routine_id: routine for routine in self.routines}
        override = (self.day_plan or {}).get(day.isoformat())
        if override == REST:
            return []
        if override in by_id:
            return [by_id[override]]
        return [
            by_id[routine_id]
            for routine_id in self.week.get(str(_weekday(day)), [])
            if routine_id in by_id
        ]

    def start_of_week(self, today: date | None = None) -> date:
        """Return the first day of the week of today, by the week start setting."""
        today = today or date.today()  # noqa: DTZ011
        week_start = (
            self.week_start if self.week_start in (SUNDAY, SATURDAY) else MONDAY
        )
        return today - timedelta(days=(_weekday(today) - week_start) % 7)

    def workouts_this_week(self, today: date | None = None) -> list[Workout]:
        """Return the workouts from the start of the week up to today."""
        today = today or date.today()  # noqa: DTZ011
        first = self.start_of_week(today)
        return [w for w in self.workouts or [] if first <= w.date <= today]


@dataclass
class ProfileResponse(DataClassORJSONMixin):
    """The response of the profile data route.

    The state is None until a device synced the profile for the first time.
    """

    rev: int
    state: Profile | None = None
