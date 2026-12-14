"""Asynchronous Python client for openGym."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from http import HTTPStatus
from typing import TYPE_CHECKING, Any, Self

from aiohttp import ClientError, ClientSession
from aiohttp.hdrs import METH_GET, METH_PUT
from mashumaro.exceptions import InvalidFieldValue, MissingField
import orjson
from yarl import URL

from aioopengym._weigh_ins import add_weigh_in
from aioopengym.exceptions import (
    OpenGymAuthenticationError,
    OpenGymConflictError,
    OpenGymConnectionError,
    OpenGymError,
    OpenGymRateLimitError,
    OpenGymScopeError,
)
from aioopengym.models import ProfileResponse, Revision, TokenInfo

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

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

    async def _request(
        self,
        uri: str,
        *,
        method: str = METH_GET,
        data: dict[str, Any] | None = None,
    ) -> str:
        """Handle a request to the openGym API."""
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
                response = await self.session.request(
                    method, url, headers=headers, json=data
                )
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
        if response.status == HTTPStatus.FORBIDDEN:
            msg = f"The API token may not make this change: {body}"
            raise OpenGymScopeError(msg)
        if response.status == HTTPStatus.CONFLICT:
            msg = f"The profile changed during the write: {body}"
            raise OpenGymConflictError(msg)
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

    async def add_weight(self, weight: float, when: datetime) -> None:
        """Log a weigh-in at a moment, in the unit of the profile.

        ``when`` must carry its time zone: openGym stores the local date and
        time of the weigh-in. The token needs Change directly for body weight.
        """
        if when.tzinfo is None:
            msg = "The moment of a weigh-in needs a time zone"
            raise ValueError(msg)
        # Another device can write between the read and the write. The server
        # then refuses the write, so read again and retry once.
        try:
            await self._write_weight(weight, when)
        except OpenGymConflictError:
            await self._write_weight(weight, when)

    async def _write_weight(self, weight: float, when: datetime) -> None:
        """Read the weigh-ins, add one and write them over the read revision."""
        raw = _decode(
            orjson.loads,  # pylint: disable=no-member
            await self._request("data"),
        )
        state = raw.get("state") if isinstance(raw, dict) else None
        if not isinstance(state, dict):
            msg = "No device synced this profile yet"
            raise OpenGymError(msg)
        bodyweight = add_weigh_in(
            state.get("bodyweight") or [], state.get("bwDaily"), weight, when
        )
        body: dict[str, Any] = {
            "state": {"bodyweight": bodyweight},
            "baseRev": raw.get("rev", 0),
        }
        if wid := raw.get("wid"):
            body["baseWid"] = wid
        await self._request("data", method=METH_PUT, data=body)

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
