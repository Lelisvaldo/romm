"""The EA app's game library, read the way Lutris reads it.

EA has no sign-in for other apps. The account site trades its long-lived
"remid" login cookie for an access token, and the EA app's GraphQL service
lists the games that token's account owns.
"""

import json
from http.cookies import SimpleCookie
from typing import Any, Final, NamedTuple

import aiohttp
from aiohttp.client import ClientTimeout
from yarl import URL

EA_ACCOUNTS_URL: Final = "https://accounts.ea.com/"
EA_TOKEN_URL: Final = "https://accounts.ea.com/connect/auth"
EA_TOKEN_PARAMS: Final = {
    "client_id": "ORIGIN_JS_SDK",
    "response_type": "token",
    "redirect_uri": "nucleus:rest",
    "prompt": "none",
}
EA_GRAPHQL_URL: Final = "https://service-aggregation-layer.juno.ea.com/graphql"
# The cookies a signed-in browser holds for accounts.ea.com that sign in again.
EA_LOGIN_COOKIES: Final = ("remid", "sid")
EA_LAUNCH_URL: Final = "origin2://game/launch?offerIds={offer_id}"
EA_STORE_URL: Final = "https://www.ea.com/ea-app"
EA_REQUEST_TIMEOUT_SECONDS: Final = 30
# GraphQL answers this many owned products, or offers, per request.
EA_PAGE_SIZE: Final = 100
EA_MAX_PAGES: Final = 50
EA_USER_AGENT: Final = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_OWNED_QUERY: Final = """query owned($limit: Int, $next: String) {
  me {
    ownedGameProducts(
      locale: "DEFAULT"
      entitlementEnabled: true
      storefronts: [EA]
      type: [DIGITAL_FULL_GAME, PACKAGED_FULL_GAME]
      platforms: [PC]
      paging: {limit: $limit, next: $next}
    ) {
      next
      items { originOfferId product { baseItem { gameType } } }
    }
  }
}"""
_OFFERS_QUERY: Final = """query offers($offerIds: [String!]!) {
  gameProducts(offerIds: $offerIds, locale: "DEFAULT") {
    items {
      originOfferId
      baseItem { title packArt { largestImage { path } } }
    }
  }
}"""
_PLAYER_QUERY: Final = "query { me { player { pd displayName } } }"


class EaAuthError(Exception):
    """EA refused the saved login, so the user has to sign in again."""


class EaAPIError(Exception):
    """EA didn't answer, or answered something unreadable."""


class EaGame(NamedTuple):
    offer_id: str
    name: str
    cover_url: str


class EaAccount(NamedTuple):
    user_id: str
    display_name: str


def ea_cookies_from(pasted: str) -> dict[str, str]:
    """The login cookies in what the user pasted: a bare remid, or a cookie line."""
    text = pasted.strip()
    if "=" not in text:
        return {"remid": text} if text else {}
    cookie: SimpleCookie = SimpleCookie()
    try:
        cookie.load(text)
    except Exception:
        return {}
    return {
        name: cookie[name].value
        for name in EA_LOGIN_COOKIES
        if name in cookie and cookie[name].value
    }


def _jar(cookies: dict[str, str]) -> aiohttp.CookieJar:
    jar = aiohttp.CookieJar()
    jar.update_cookies(cookies, URL(EA_ACCOUNTS_URL))
    return jar


class EaService:
    async def _graphql(
        self, session: aiohttp.ClientSession, token: str, query: str, variables: Any
    ) -> dict[str, Any]:
        async with session.post(
            EA_GRAPHQL_URL,
            json={"query": query, "variables": variables},
            headers={"authorization": f"Bearer {token}"},
        ) as res:
            status = res.status
            body = await res.read()
        if status in (401, 403):
            raise EaAuthError(f"EA refused the account's token (HTTP {status})")
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise EaAPIError(f"EA answered HTTP {status} with no JSON") from exc
        if status != 200 or not isinstance(data, dict) or data.get("errors"):
            raise EaAPIError(f"EA answered HTTP {status} for the library")
        return data.get("data") or {}

    async def _token(self, session: aiohttp.ClientSession) -> str:
        async with session.get(EA_TOKEN_URL, params=EA_TOKEN_PARAMS) as res:
            body = await res.read()
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise EaAuthError("EA asked to sign in again") from exc
        if not isinstance(data, dict) or not data.get("access_token"):
            raise EaAuthError("EA refused the saved login")
        return str(data["access_token"])

    async def get_library(
        self, cookies: dict[str, str]
    ) -> tuple[EaAccount, list[EaGame], dict[str, str]]:
        """The account, its PC games and the login cookies to keep for next time.

        Raises:
            EaAuthError: The cookies no longer sign in.
            EaAPIError: EA didn't answer with the library.
        """
        jar = _jar(cookies)
        try:
            async with aiohttp.ClientSession(
                cookie_jar=jar,
                headers={"user-agent": EA_USER_AGENT},
                timeout=ClientTimeout(total=EA_REQUEST_TIMEOUT_SECONDS),
            ) as session:
                token = await self._token(session)
                player = (
                    (await self._graphql(session, token, _PLAYER_QUERY, {})).get("me")
                    or {}
                ).get("player") or {}
                offer_ids = await self._owned_offer_ids(session, token)
                games = await self._games(session, token, offer_ids)
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise EaAPIError(f"EA didn't answer: {exc}") from exc

        renewed = {
            morsel.key: morsel.value
            for morsel in jar
            if morsel.key in EA_LOGIN_COOKIES and morsel.value
        }
        account = EaAccount(
            user_id=str(player.get("pd") or ""),
            display_name=str(player.get("displayName") or ""),
        )
        return account, games, {**cookies, **renewed}

    async def _owned_offer_ids(
        self, session: aiohttp.ClientSession, token: str
    ) -> list[str]:
        offer_ids: list[str] = []
        cursor: str | None = None
        for _ in range(EA_MAX_PAGES):
            data = await self._graphql(
                session, token, _OWNED_QUERY, {"limit": EA_PAGE_SIZE, "next": cursor}
            )
            owned = (data.get("me") or {}).get("ownedGameProducts") or {}
            for item in owned.get("items") or []:
                base = ((item.get("product") or {}).get("baseItem")) or {}
                offer_id = item.get("originOfferId")
                if offer_id and base.get("gameType") == "BASE_GAME":
                    offer_ids.append(str(offer_id))
            cursor = owned.get("next")
            if not cursor:
                break
        return list(dict.fromkeys(offer_ids))

    async def _games(
        self, session: aiohttp.ClientSession, token: str, offer_ids: list[str]
    ) -> list[EaGame]:
        games: list[EaGame] = []
        for start in range(0, len(offer_ids), EA_PAGE_SIZE):
            chunk = offer_ids[start : start + EA_PAGE_SIZE]
            data = await self._graphql(
                session, token, _OFFERS_QUERY, {"offerIds": chunk}
            )
            for item in (data.get("gameProducts") or {}).get("items") or []:
                base = item.get("baseItem") or {}
                title = str(base.get("title") or "").strip()
                if not item.get("originOfferId") or not title:
                    continue
                art = ((base.get("packArt") or {}).get("largestImage")) or {}
                games.append(
                    EaGame(
                        offer_id=str(item["originOfferId"]),
                        name=title,
                        cover_url=str(art.get("path") or ""),
                    )
                )
        return games
