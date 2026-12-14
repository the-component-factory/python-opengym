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


@dataclass
class ProfileResponse(DataClassORJSONMixin):
    """The response of the profile data route.

    The state is None until a device synced the profile for the first time.
    """

    rev: int
    state: Profile | None = None
