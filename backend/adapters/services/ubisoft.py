"""Ubisoft Connect's game library, read the way the ubisoft.com site reads it.

Ubisoft has no sign-in for other apps. The ubisoft.com site keeps a
"remember me" ticket in the browser, which trades for a session ticket that
the Ubisoft Connect GraphQL service accepts for the same site app.
"""

import json
from typing import Any, Final, NamedTuple

import aiohttp
from aiohttp.client import ClientTimeout

# The ubisoft.com site's app: it issues the ticket the user pastes, and the
# GraphQL gateway still serves it.
UBISOFT_APP_ID: Final = "f35adcb5-1911-440c-b1c9-48fdc1701c68"
UBISOFT_SESSIONS_URL: Final = "https://public-ubiservices.ubi.com/v3/profiles/sessions"
UBISOFT_GRAPHQL_URL: Final = (
    "https://public-ubiservices.ubi.com/v1/profiles/me/uplay/graphql"
)
UBISOFT_STORE_URL: Final = "https://store.ubisoft.com/"
UBISOFT_REQUEST_TIMEOUT_SECONDS: Final = 30
UBISOFT_USER_AGENT: Final = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_GAMES_QUERY: Final = """query owned {
  viewer {
    ownedGames: games(filterBy: {isOwned: true}) {
      nodes {
        id
        name
        viewer { meta { ownedPlatformGroups { type } } }
      }
    }
  }
}"""


class UbisoftAuthError(Exception):
    """Ubisoft refused the saved login, so the user has to sign in again."""


class UbisoftAPIError(Exception):
    """Ubisoft didn't answer, or answered something unreadable."""


def _reason(data: Any, status: int) -> str:
    """Ubisoft's own explanation in an error answer, or the HTTP status."""
    if isinstance(data, dict):
        errors = data.get("errors")
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            return str(errors[0].get("message") or f"HTTP {status}")
        if data.get("message"):
            return str(data["message"])
    return f"HTTP {status}"


def _json(body: bytes) -> Any:
    try:
        return json.loads(body)
    except ValueError:
        return None


class UbisoftGame(NamedTuple):
    game_id: str
    name: str


class UbisoftAccount(NamedTuple):
    user_id: str
    name: str


def ubisoft_ticket_from(pasted: str) -> str:
    """The remember-me ticket in what the user pasted: the bare ticket, or the
    PRODrememberMe value ubisoft.com keeps in local storage."""
    text = pasted.strip()
    try:
        data = json.loads(text)
    except ValueError:
        return text
    if isinstance(data, dict):
        return str(data.get("rememberMeTicket") or data.get("ticket") or "")
    return text if isinstance(data, str) else ""


def _owned_on_pc(node: dict[str, Any]) -> bool:
    groups = (((node.get("viewer") or {}).get("meta")) or {}).get(
        "ownedPlatformGroups"
    ) or []
    for group in groups:
        # Each group is a list of platforms bought together.
        for platform in group if isinstance(group, list) else [group]:
            if isinstance(platform, dict) and platform.get("type") == "PC":
                return True
    return False


class UbisoftService:
    async def _session(
        self, session: aiohttp.ClientSession, remember_me: str
    ) -> dict[str, Any]:
        async with session.post(
            UBISOFT_SESSIONS_URL,
            json={"rememberMe": True},
            headers={"authorization": f"rm_v1 t={remember_me}"},
        ) as res:
            status = res.status
            data = _json(await res.read())
        if status in (400, 401, 403):
            raise UbisoftAuthError(
                f"Ubisoft refused the saved login: {_reason(data, status)}"
            )
        if status != 200 or not isinstance(data, dict) or not data.get("ticket"):
            raise UbisoftAPIError(f"Ubisoft didn't sign in: {_reason(data, status)}")
        return data

    async def _owned(
        self, session: aiohttp.ClientSession, auth: dict[str, Any]
    ) -> list[dict[str, Any]]:
        async with session.post(
            UBISOFT_GRAPHQL_URL,
            json={"query": _GAMES_QUERY},
            headers={
                "authorization": f"Ubi_v1 t={auth['ticket']}",
                "ubi-sessionid": str(auth.get("sessionId") or ""),
            },
        ) as res:
            status = res.status
            data = _json(await res.read())
        codes = [
            error.get("extensions", {}).get("code")
            for error in (data or {}).get("errors") or []
            if isinstance(error, dict)
        ]
        if status == 401 or "INVALID_TICKET" in codes:
            raise UbisoftAuthError(
                f"Ubisoft refused the session: {_reason(data, status)}"
            )
        if status != 200 or not isinstance(data, dict) or data.get("errors"):
            raise UbisoftAPIError(
                f"Ubisoft didn't list the library: {_reason(data, status)}"
            )
        viewer = (data.get("data") or {}).get("viewer") or {}
        return (viewer.get("ownedGames") or {}).get("nodes") or []

    async def get_library(
        self, remember_me: str
    ) -> tuple[UbisoftAccount, list[UbisoftGame], str]:
        """The account, its PC games and the remember-me ticket to keep.

        Raises:
            UbisoftAuthError: The ticket no longer signs in.
            UbisoftAPIError: Ubisoft didn't answer with the library.
        """
        try:
            async with aiohttp.ClientSession(
                headers={
                    "user-agent": UBISOFT_USER_AGENT,
                    "ubi-appid": UBISOFT_APP_ID,
                },
                timeout=ClientTimeout(total=UBISOFT_REQUEST_TIMEOUT_SECONDS),
            ) as session:
                auth = await self._session(session, remember_me)
                nodes = await self._owned(session, auth)
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise UbisoftAPIError(f"Ubisoft didn't answer: {exc}") from exc

        games: dict[str, UbisoftGame] = {}
        for node in nodes:
            name = str(node.get("name") or "").strip()
            game_id = str(node.get("id") or "")
            if game_id and name and _owned_on_pc(node):
                games.setdefault(game_id, UbisoftGame(game_id, name))
        account = UbisoftAccount(
            user_id=str(auth.get("userId") or ""),
            name=str(auth.get("nameOnPlatform") or ""),
        )
        renewed = str(auth.get("rememberMeTicket") or remember_me)
        return account, list(games.values()), renewed
