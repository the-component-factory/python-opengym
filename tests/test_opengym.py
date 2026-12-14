"""Tests for the openGym client."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from aiohttp.hdrs import METH_GET, METH_PUT
from aiointercept import aiointercept
import pytest

from aioopengym import (
    OpenGymAuthenticationError,
    OpenGymClient,
    OpenGymConflictError,
    OpenGymConnectionError,
    OpenGymError,
    OpenGymRateLimitError,
    OpenGymScopeError,
    Profile,
    ProfileResponse,
    Workout,
)

from . import load_fixture
from .const import HEADERS, URL

if TYPE_CHECKING:
    from syrupy import SnapshotAssertion

TODAY = date(2026, 12, 13)


async def test_get_token_info(
    responses: aiointercept,
    client: OpenGymClient,
    snapshot: SnapshotAssertion,
) -> None:
    """Test reading the token info."""
    responses.get(f"{URL}me", status=200, body=load_fixture("token_me.json"))
    assert await client.get_token_info() == snapshot
    responses.assert_called_once_with(f"{URL}me", METH_GET, headers=HEADERS)


async def test_get_token_info_no_expiry(
    responses: aiointercept, client: OpenGymClient
) -> None:
    """Test a token that runs until it is revoked."""
    responses.get(f"{URL}me", status=200, body=load_fixture("token_me_no_expiry.json"))
    info = await client.get_token_info()
    assert info.token.expires is None


async def test_get_revision(responses: aiointercept, client: OpenGymClient) -> None:
    """Test reading the revision."""
    responses.get(f"{URL}data/rev", status=200, body=load_fixture("rev.json"))
    assert await client.get_revision() == 42


async def test_get_profile(
    responses: aiointercept,
    client: OpenGymClient,
    snapshot: SnapshotAssertion,
) -> None:
    """Test reading the profile. Rows without a date or weight are dropped."""
    responses.get(f"{URL}data", status=200, body=load_fixture("profile.json"))
    assert await client.get_profile() == snapshot


async def test_get_profile_not_synced(
    responses: aiointercept, client: OpenGymClient
) -> None:
    """Test a profile that no device synced yet."""
    responses.get(
        f"{URL}data", status=200, body=load_fixture("profile_not_synced.json")
    )
    assert await client.get_profile() == ProfileResponse(rev=0, state=None)


async def test_url_with_path(responses: aiointercept) -> None:
    """Test a server that runs under a path."""
    responses.get(
        "https://example.com/gym/api/token/data/rev",
        status=200,
        body=load_fixture("rev.json"),
    )
    async with OpenGymClient("https://example.com/gym/", "ogt_token") as client:
        assert await client.get_revision() == 42


async def test_own_session_closes(responses: aiointercept) -> None:
    """Test that the client closes the session it made."""
    responses.get(f"{URL}data/rev", status=200, body=load_fixture("rev.json"))
    async with OpenGymClient("https://gym.example.com", "ogt_token") as client:
        await client.get_revision()
        assert client.session is not None
    assert client.session.closed


@pytest.mark.parametrize(
    ("status", "exception"),
    [
        (401, OpenGymAuthenticationError),
        (429, OpenGymRateLimitError),
        (404, OpenGymError),
        (503, OpenGymError),
    ],
)
async def test_http_errors(
    responses: aiointercept,
    client: OpenGymClient,
    status: int,
    exception: type[OpenGymError],
) -> None:
    """Test the errors for HTTP status codes."""
    responses.get(f"{URL}me", status=status, body='{"error": "x"}')
    with pytest.raises(exception):
        await client.get_token_info()


async def test_connection_error(responses: aiointercept, client: OpenGymClient) -> None:
    """Test a closed connection."""
    responses.get(f"{URL}me", exception=True)
    with pytest.raises(OpenGymConnectionError):
        await client.get_token_info()


async def test_timeout(client: OpenGymClient) -> None:
    """Test a request that takes too long."""
    assert client.session is not None
    with (
        patch.object(client.session, "request", side_effect=TimeoutError),
        pytest.raises(OpenGymConnectionError),
    ):
        await client.get_token_info()


@pytest.mark.parametrize("body", ["not json", '{"user": {}}'])
async def test_invalid_body(
    responses: aiointercept, client: OpenGymClient, body: str
) -> None:
    """Test a body that does not match the model."""
    responses.get(f"{URL}me", status=200, body=body)
    with pytest.raises(OpenGymError):
        await client.get_token_info()


def _puts(responses: aiointercept) -> list[Any]:
    return [
        request
        for (method, _url), requests in responses.requests.items()
        if method == METH_PUT
        for request in requests
    ]


async def test_add_weight(responses: aiointercept, client: OpenGymClient) -> None:
    """Test that a weigh-in writes only the weigh-ins over the read revision."""
    responses.get(f"{URL}data", status=200, body=load_fixture("profile.json"))
    responses.put(f"{URL}data", status=200, body='{"ok": true, "rev": 43}')
    when = datetime(2026, 12, 13, 7, 30, tzinfo=UTC)
    await client.add_weight(79.8, when)
    (call,) = _puts(responses)
    body = call.kwargs["json"]
    assert body["baseRev"] == 42
    assert body["baseWid"] == "w_19ab"
    assert list(body["state"]) == ["bodyweight"]
    day = next(d for d in body["state"]["bodyweight"] if d["d"] == "2026-12-13")
    assert day["w"] == 79.8
    assert day["ins"][0]["at"] == "07:30"


async def test_add_weight_retries_conflict(
    responses: aiointercept, client: OpenGymClient
) -> None:
    """Test that a write over a moved revision reads again and retries once."""
    responses.get(
        f"{URL}data", status=200, body=load_fixture("profile_minimal.json"), repeat=2
    )
    responses.put(f"{URL}data", status=409, body='{"error": "conflict"}')
    responses.put(f"{URL}data", status=200, body='{"ok": true}')
    await client.add_weight(80, datetime(2026, 12, 13, 7, 30, tzinfo=UTC))
    assert len(_puts(responses)) == 2


async def test_add_weight_conflict_twice(
    responses: aiointercept, client: OpenGymClient
) -> None:
    """Test that a second conflict raises."""
    responses.get(
        f"{URL}data", status=200, body=load_fixture("profile_minimal.json"), repeat=2
    )
    responses.put(f"{URL}data", status=409, body='{"error": "conflict"}', repeat=2)
    with pytest.raises(OpenGymConflictError):
        await client.add_weight(80, datetime(2026, 12, 13, 7, 30, tzinfo=UTC))


async def test_add_weight_scope(responses: aiointercept, client: OpenGymClient) -> None:
    """Test a token that may only see body weight."""
    responses.get(f"{URL}data", status=200, body=load_fixture("profile_minimal.json"))
    responses.put(f"{URL}data", status=403, body='{"code": "scope"}')
    with pytest.raises(OpenGymScopeError):
        await client.add_weight(80, datetime(2026, 12, 13, 7, 30, tzinfo=UTC))


@pytest.mark.parametrize("body", ['{"state": null, "rev": 0}', "[]"])
async def test_add_weight_not_synced(
    responses: aiointercept, client: OpenGymClient, body: str
) -> None:
    """Test a profile that no device synced yet."""
    responses.get(f"{URL}data", status=200, body=body)
    with pytest.raises(OpenGymError, match="synced"):
        await client.add_weight(80, datetime(2026, 12, 13, 7, 30, tzinfo=UTC))


async def test_add_weight_needs_time_zone(client: OpenGymClient) -> None:
    """Test that a moment without a time zone is refused."""
    with pytest.raises(ValueError, match="time zone"):
        await client.add_weight(80, datetime(2026, 12, 13, 7, 30))  # noqa: DTZ001


def _profile() -> Profile:
    state = ProfileResponse.from_json(load_fixture("profile.json")).state
    assert state is not None
    return state


def test_latest_weight() -> None:
    """Test that the newest weigh-in skips future dates."""
    entry = _profile().latest_weight(TODAY)
    assert entry is not None
    assert entry.date == date(2026, 12, 12)
    assert entry.weight == 80.1


def test_last_workout() -> None:
    """Test that the last workout is the latest one of the latest day."""
    workout = _profile().last_workout(TODAY)
    assert workout is not None
    assert workout.workout_id == "w_a3"
    assert workout.duration == timedelta(minutes=30)


def test_workout_count() -> None:
    """Test counting workouts in a window that includes today."""
    profile = _profile()
    assert profile.workout_count(7, TODAY) == 2
    assert profile.workout_count(8, TODAY) == 3
    assert profile.workout_count(30, TODAY) == 4


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 14), ["r_push"]),
        (date(2026, 12, 15), []),
        (date(2026, 12, 16), []),
        (date(2026, 12, 17), ["r_pull"]),
        (date(2026, 12, 18), ["r_push", "r_pull"]),
        (date(2026, 12, 19), []),
        (date(2026, 12, 21), ["r_push"]),
    ],
    ids=["weekday", "no_plan", "rest", "override", "combined", "bad", "next_week"],
)
def test_planned_routines(day: date, expected: list[str]) -> None:
    """Test the plan of a day: overrides first, then the weekday plan."""
    routines = _profile().planned_routines(day)
    assert routines is not None
    assert [routine.routine_id for routine in routines] == expected


@pytest.mark.parametrize(
    ("queue", "follows"),
    [
        ({"ids": ["r_push"], "startsOn": "2026-12-14"}, True),
        ({"ids": ["r_gone"]}, False),
        ({"ids": ["r_push"], "strict": True}, False),
        ({"ids": ["r_push"], "strict": True, "since": 1}, True),
        ({"label": "no ids"}, False),
    ],
)
def test_follows_queue(queue: dict[str, Any], follows: bool) -> None:  # noqa: FBT001
    """Test that the plan is unknown when a queue decides it."""
    profile = replace(_profile(), queue=queue)
    assert profile.follows_queue is follows
    planned = profile.planned_routines(date(2026, 12, 14))
    assert (planned is None) is follows


def test_plan_unknown_without_scope() -> None:
    """Test that the plan is unknown when the token may not read it."""
    assert Profile().planned_routines(date(2026, 12, 14)) is None


@pytest.mark.parametrize(
    ("week_start", "first"),
    [
        (1, date(2026, 12, 7)),
        (0, date(2026, 12, 13)),
        (6, date(2026, 12, 12)),
        (3, date(2026, 12, 7)),
    ],
    ids=["monday", "sunday", "saturday", "unknown_is_monday"],
)
def test_start_of_week(week_start: int, first: date) -> None:
    """Test the first day of the week of Sunday 13 December 2026."""
    profile = replace(_profile(), week_start=week_start)
    assert profile.start_of_week(TODAY) == first


def test_workouts_this_week() -> None:
    """Test the workouts from Monday up to today."""
    workouts = _profile().workouts_this_week(TODAY)
    assert [w.workout_id for w in workouts] == ["w_a2", "w_a3"]
    assert Profile().workouts_this_week() == []
    assert Profile().start_of_week() <= date.today()  # noqa: DTZ011


def test_workout_without_times() -> None:
    """Test a workout without a start and end."""
    workout = next(w for w in _profile().workouts or [] if w.workout_id == "w_a4")
    assert workout.duration is None
    assert workout.volume is None


def test_workout_without_duration() -> None:
    """Test that an imported workout with the same start and end has no duration."""
    moment = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
    workout = Workout(date=date(2026, 12, 13), start=moment, end=moment)
    assert workout.duration is None


def test_profile_serializes_timestamps() -> None:
    """Test that timestamps serialize back to milliseconds."""
    raw = ProfileResponse.from_json(load_fixture("profile.json")).to_dict()
    assert raw["state"]["workouts"][0]["start"] == 1796547600000


def test_profile_without_lists() -> None:
    """Test a profile where the token reads no lists."""
    profile = Profile.from_dict({"unit": "lb", "workouts": None})
    assert profile.workouts is None
    assert profile.bodyweight is None


def test_empty_profile_defaults_to_today() -> None:
    """Test the helpers on a profile without data."""
    profile = Profile()
    assert profile.latest_weight() is None
    assert profile.last_workout() is None
    assert profile.workout_count(7) == 0
