"""Asynchronous Python client for openGym."""

from collections.abc import AsyncGenerator

import aiohttp
from aiointercept import aiointercept
import pytest

from aioopengym import OpenGymClient
from syrupy import SnapshotAssertion

from .syrupy import OpenGymSnapshotExtension


@pytest.fixture(name="snapshot")
def snapshot_assertion(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """Return snapshot assertion fixture with the openGym extension."""
    return snapshot.use_extension(OpenGymSnapshotExtension)


@pytest.fixture
async def client() -> AsyncGenerator[OpenGymClient]:
    """Return an openGym client."""
    async with (
        aiohttp.ClientSession() as session,
        OpenGymClient(
            "https://gym.example.com", "ogt_token", session=session
        ) as opengym_client,
    ):
        yield opengym_client


@pytest.fixture(name="responses")
async def aiointercept_fixture() -> AsyncGenerator[aiointercept]:
    """Return aiointercept fixture."""
    async with aiointercept(mock_external_urls=True) as mocked_responses:
        yield mocked_responses
