"""Microsoft's sign-in and the Xbox Live APIs, as Playnite and xbox-webapi use them."""

import json
from datetime import datetime
from typing import Any, Final, NamedTuple, TypedDict
from urllib.parse import parse_qs, urlencode, urlparse

import aiohttp
from aiohttp.client import ClientTimeout

from logger.logger import log
from utils.context import ctx_aiohttp_session
from utils.rate_limiter import RateLimiter

# Playnite's public desktop client: no secret, and its redirect is a blank
# Microsoft page whose address carries the code.
XBOX_CLIENT_ID: Final = "38cd2fa8-66fd-4760-afb2-405eb65d5b0c"
XBOX_REDIRECT_URI: Final = "https://login.live.com/oauth20_desktop.srf"
XBOX_SCOPE: Final = "Xboxlive.signin Xboxlive.offline_access"
XBOX_AUTH_URL: Final = "https://login.live.com/oauth20_authorize.srf"
XBOX_TOKEN_URL: Final = "https://login.live.com/oauth20_token.srf"
XBOX_USER_AUTH_URL: Final = "https://user.auth.xboxlive.com/user/authenticate"
XBOX_XSTS_URL: Final = "https://xsts.auth.xboxlive.com/xsts/authorize"
XBOX_TITLE_HISTORY_URL: Final = (
    "https://titlehub.xboxlive.com/users/xuid({xuid})"
    "/titles/titlehistory/decoration/detail,image"
)
XBOX_USER_STATS_URL: Final = "https://userstats.xboxlive.com/batch"
XBOX_STORE_URL: Final = "https://www.xbox.com/games"
XBOX_LAUNCH_URL: Final = "ms-windows-store://pdp/?PFN={pfn}"
XBOX_REQUEST_TIMEOUT_SECONDS: Final = 30
# Devices that mean the title runs on a Windows PC.
XBOX_PC_DEVICES: Final = frozenset({"PC", "Win32"})
# Portrait art first, the square tile as a last resort.
XBOX_COVER_TYPES: Final = ("Poster", "BoxArt")
# userstats answers for this many titles per request.
XBOX_STATS_BATCH: Final = 50

_rate_limiter = RateLimiter(4)


class XboxAuthError(Exception):
    """Microsoft refused the code or token, so the user has to sign in again."""


class XboxAPIError(Exception):
    """Xbox Live didn't answer, or answered something unreadable."""


class XboxTokens(TypedDict):
    refresh_token: str


class XboxSession(NamedTuple):
    """What every Xbox Live call needs, valid for some hours."""

    xuid: str
    gamertag: str
    authorization: str


class XboxTitle(NamedTuple):
    title_id: int
    name: str
    pfn: str | None
    cover_url: str
    last_played_at: datetime | None


def xbox_login_url() -> str:
    query = {
        "client_id": XBOX_CLIENT_ID,
        "response_type": "code",
        "approval_prompt": "auto",
        "scope": XBOX_SCOPE,
        "redirect_uri": XBOX_REDIRECT_URI,
    }
    return f"{XBOX_AUTH_URL}?{urlencode(query)}"


def xbox_code_from(pasted: str) -> str | None:
    """The code in the address Microsoft's sign-in ends on, or the bare code."""
    text = pasted.strip()
    if not text:
        return None
    if "://" not in text and "=" not in text and "/" not in text:
        return text
    codes = parse_qs(urlparse(text).query).get("code")
    return codes[0] if codes and codes[0] else None


def title_from(body: dict[str, Any]) -> XboxTitle | None:
    """A title from the history if it is a game that runs on PC, else None."""
    if body.get("type") != "Game" or not XBOX_PC_DEVICES & set(
        body.get("devices") or []
    ):
        return None
    try:
        title_id = int(body["titleId"])
    except KeyError, TypeError, ValueError:
        return None
    images = {image.get("type"): image.get("url") for image in body.get("images") or []}
    cover = next(
        (images[kind] for kind in XBOX_COVER_TYPES if images.get(kind)),
        body.get("displayImage") or "",
    )
    played = (body.get("titleHistory") or {}).get("lastTimePlayed")
    try:
        last_played = (
            datetime.fromisoformat(str(played).replace("Z", "+00:00"))
            if played
            else None
        )
    except ValueError:
        last_played = None
    return XboxTitle(
        title_id=title_id,
        name=str(body.get("name") or ""),
        pfn=body.get("pfn") or None,
        cover_url=str(cover),
        last_played_at=last_played,
    )


def _claims(body: Any) -> dict[str, Any]:
    try:
        return dict(body["DisplayClaims"]["xui"][0])
    except (KeyError, IndexError, TypeError) as exc:
        raise XboxAuthError("Xbox Live's token answer lacks the user claims") from exc


class XboxService:
    async def _send(
        self,
        method: str,
        url: str,
        *,
        data: dict[str, str] | None = None,
        payload: Any = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, Any]:
        await _rate_limiter.acquire()
        try:
            res = await ctx_aiohttp_session.get().request(
                method,
                url,
                data=data,
                json=payload,
                headers=headers,
                timeout=ClientTimeout(total=XBOX_REQUEST_TIMEOUT_SECONDS),
                allow_redirects=False,
            )
            body = await res.read()
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise XboxAPIError(f"Xbox Live didn't answer: {exc}") from exc
        try:
            return res.status, json.loads(body) if body else None
        except json.JSONDecodeError:
            return res.status, None

    async def _oauth(self, fields: dict[str, str]) -> tuple[XboxTokens, str]:
        status, body = await self._send(
            "POST",
            XBOX_TOKEN_URL,
            data={
                **fields,
                "client_id": XBOX_CLIENT_ID,
                "redirect_uri": XBOX_REDIRECT_URI,
                "scope": XBOX_SCOPE,
            },
        )
        if status != 200 or not isinstance(body, dict) or "access_token" not in body:
            reason = body.get("error_description") if isinstance(body, dict) else None
            raise XboxAuthError(
                f"Microsoft refused the sign-in (HTTP {status})"
                + (f": {reason}" if reason else "")
            )
        return (
            XboxTokens(refresh_token=str(body.get("refresh_token") or "")),
            str(body["access_token"]),
        )

    async def _session(self, access_token: str) -> XboxSession:
        headers = {"x-xbl-contract-version": "1"}
        status, user = await self._send(
            "POST",
            XBOX_USER_AUTH_URL,
            headers=headers,
            payload={
                "RelyingParty": "http://auth.xboxlive.com",
                "TokenType": "JWT",
                "Properties": {
                    "AuthMethod": "RPS",
                    "SiteName": "user.auth.xboxlive.com",
                    "RpsTicket": f"d={access_token}",
                },
            },
        )
        if status != 200 or not isinstance(user, dict) or "Token" not in user:
            raise XboxAuthError(f"Xbox Live refused the account (HTTP {status})")
        status, xsts = await self._send(
            "POST",
            XBOX_XSTS_URL,
            headers=headers,
            payload={
                "RelyingParty": "http://xboxlive.com",
                "TokenType": "JWT",
                "Properties": {"UserTokens": [user["Token"]], "SandboxId": "RETAIL"},
            },
        )
        if status != 200 or not isinstance(xsts, dict) or "Token" not in xsts:
            raise XboxAuthError(
                f"Xbox Live refused the account (HTTP {status}). "
                "It needs an Xbox profile and can't be a child account"
            )
        claims = _claims(xsts)
        return XboxSession(
            xuid=str(claims.get("xid") or ""),
            gamertag=str(claims.get("gtg") or ""),
            authorization=f"XBL3.0 x={claims.get('uhs')};{xsts['Token']}",
        )

    async def sign_in(self, code: str) -> tuple[XboxTokens, XboxSession]:
        tokens, access = await self._oauth(
            {"grant_type": "authorization_code", "code": code}
        )
        return tokens, await self._session(access)

    async def resume(self, tokens: XboxTokens) -> tuple[XboxTokens, XboxSession]:
        """A fresh session; Microsoft may hand back a new refresh token with it."""
        fresh, access = await self._oauth(
            {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]}
        )
        if not fresh["refresh_token"]:
            fresh = tokens
        return fresh, await self._session(access)

    def _headers(self, session: XboxSession) -> dict[str, str]:
        return {
            "authorization": session.authorization,
            "x-xbl-contract-version": "2",
            "accept-language": "en-US",
        }

    async def get_titles(self, session: XboxSession) -> list[XboxTitle]:
        """Every PC game in the account's title history."""
        status, body = await self._send(
            "GET",
            XBOX_TITLE_HISTORY_URL.format(xuid=session.xuid),
            headers=self._headers(session),
        )
        if status in (401, 403):
            raise XboxAuthError(
                f"Xbox Live refused the account's token (HTTP {status})"
            )
        if status != 200 or not isinstance(body, dict):
            raise XboxAPIError(
                f"Xbox Live answered HTTP {status} for the title history"
            )
        titles = (title_from(entry) for entry in body.get("titles") or [])
        return [title for title in titles if title is not None and title.name]

    async def get_minutes_played(
        self, session: XboxSession, title_ids: list[int]
    ) -> dict[int, int]:
        """Minutes played per title, or what Xbox Live would share of it."""
        minutes: dict[int, int] = {}
        for start in range(0, len(title_ids), XBOX_STATS_BATCH):
            chunk = title_ids[start : start + XBOX_STATS_BATCH]
            status, body = await self._send(
                "POST",
                XBOX_USER_STATS_URL,
                headers=self._headers(session),
                payload={
                    "arrangebyfield": "xuid",
                    "stats": [
                        {"name": "MinutesPlayed", "titleid": str(title_id)}
                        for title_id in chunk
                    ],
                    "xuids": [session.xuid],
                },
            )
            if status != 200 or not isinstance(body, dict):
                log.warning(f"Xbox Live didn't share playtime (HTTP {status})")
                return minutes
            for collection in body.get("statlistscollection") or []:
                for stat in collection.get("stats") or []:
                    try:
                        minutes[int(stat["titleid"])] = int(stat.get("value") or 0)
                    except KeyError, TypeError, ValueError:
                        continue
        return minutes
