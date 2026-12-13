"""Asynchronous Python client for openGym."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from http import HTTPStatus
from typing import TYPE_CHECKING, Self

from aiohttp import ClientError, ClientSession
from aiohttp.hdrs import METH_GET
from mashumaro.exceptions import InvalidFieldValue, MissingField
import orjson
from yarl import URL

from aioopengym.exceptions import (
    OpenGymAuthenticationError,
    OpenGymConnectionError,
    OpenGymError,
    OpenGymRateLimitError,
)
from aioopengym.models import ProfileResponse, Revision, TokenInfo

if TYPE_CHECKING:
    from collections.abc import Callable

VERSION = "1"


def _decode[T](decoder: Callable[[str], T], body: str) -> T:
    """Decode a response body and raise OpenGymError when it does not match."""
    try:
        return decoder(body)
    except (
        MissingField,
        InvalidFieldValue,
        orjson.JSONDecodeError,  # pylint: disable=no-member
    ) as err:
        msg = f"Unable to parse response from openGym: {err}"
        raise OpenGymError(msg) from err


@dataclass
class OpenGymClient:
    """Client for the scoped API token routes of an openGym server."""

    url: str
    token: str
    session: ClientSession | None = None
    request_timeout: int = 20
    _close_session: bool = False

    async def _request(self, uri: str) -> str:
        """Handle a GET request to the openGym API."""
        url = URL(self.url).joinpath(f"api/token/{uri}")
        headers = {
            "User-Agent": f"python-opengym/{VERSION}",
            "Authorization": f"Bearer {self.token}",
        }

        if self.session is None:
            self.session = ClientSession()
            self._close_session = True

        try:
            async with asyncio.timeout(self.request_timeout):
                response = await self.session.request(METH_GET, url, headers=headers)
                body = await response.text()
        except TimeoutError as err:
            msg = f"Timeout occurred while connecting to {url}"
            raise OpenGymConnectionError(msg) from err
        except ClientError as err:
            msg = f"Error occurred while communicating with {url}: {err}"
            raise OpenGymConnectionError(msg) from err

        if response.status == HTTPStatus.UNAUTHORIZED:
            msg = "openGym does not accept the API token"
            raise OpenGymAuthenticationError(msg)
        if response.status == HTTPStatus.TOO_MANY_REQUESTS:
            msg = "The API token used its request budget"
            raise OpenGymRateLimitError(msg)
        if response.status == HTTPStatus.NOT_FOUND:
            # The server answers 404 on these routes when it runs with
            # API_TOKENS=off, or when the URL is not an openGym server.
            msg = f"{url} not found: this is not an openGym server with API tokens on"
            raise OpenGymError(msg)
        if response.status >= HTTPStatus.BAD_REQUEST:
            msg = f"Unexpected status {response.status} from {url}: {body}"
            raise OpenGymError(msg)

        return body

    async def get_token_info(self) -> TokenInfo:
        """Return the profile and the scopes of the API token."""
        return _decode(TokenInfo.from_json, await self._request("me"))

    async def get_revision(self) -> int:
        """Return the revision of the profile. It changes on every write."""
        return _decode(Revision.from_json, await self._request("data/rev")).rev

    async def get_profile(self) -> ProfileResponse:
        """Return the part of the profile that the API token may read."""
        return _decode(ProfileResponse.from_json, await self._request("data"))

    async def close(self) -> None:
        """Close open client session."""
        if self.session and self._close_session:
            await self.session.close()

    async def __aenter__(self) -> Self:
        """Async enter."""
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        """Async exit."""
        await self.close()
