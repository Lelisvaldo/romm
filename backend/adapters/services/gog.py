"""GOG's account and catalog APIs, as the open-source Galaxy clients use them."""

import json
from datetime import datetime, timezone
from typing import Any, Final, NamedTuple, TypedDict
from urllib.parse import parse_qs, urlencode, urlparse

import aiohttp
from aiohttp.client import ClientTimeout

from logger.logger import log
from utils import get_version
from utils.context import ctx_aiohttp_session
from utils.rate_limiter import RateLimiter

# The Galaxy client's public credentials, which Heroic and gogdl ship as well.
GOG_CLIENT_ID: Final = "46899977096215655"
GOG_CLIENT_SECRET: Final = (
    "9d85c43b1482497dbbce61f6e4aa173a433796eeae2ca8c5f6129f2dc4de46d9"
)
GOG_REDIRECT_URI: Final = "https://embed.gog.com/on_login_success?origin=client"
GOG_AUTH_URL: Final = "https://auth.gog.com/auth"
GOG_TOKEN_URL: Final = "https://auth.gog.com/token"
GOG_USER_DATA_URL: Final = "https://embed.gog.com/userData.json"
GOG_OWNED_GAMES_URL: Final = "https://embed.gog.com/user/data/games"
GOG_GAMES_STATS_URL: Final = "https://www.gog.com/u/{username}/games/stats"
GOG_GAMESDB_URL: Final = "https://gamesdb.gog.com/platforms/gog/external_releases/{id}"
GOG_STORE_URL: Final = "https://www.gog.com/game/{slug}"
GOG_LAUNCH_URL: Final = "goggalaxy://openGameView/{id}"
GOG_REQUEST_TIMEOUT_SECONDS: Final = 30
# The stats endpoint pages its list; this bounds a broken one.
GOG_MAX_STATS_PAGES: Final = 100
# Refresh a little early so a token never expires mid-sync.
GOG_TOKEN_REFRESH_MARGIN_SECONDS: Final = 120

_rate_limiter = RateLimiter(4)


class GogAuthError(Exception):
    """GOG refused the code or token, so the user has to sign in again."""


class GogAPIError(Exception):
    """GOG didn't answer, or answered something unreadable."""


class GogTokens(TypedDict):
    access_token: str
    refresh_token: str
    user_id: str
    # Unix time the access token stops working.
    expires_at: float


class GogUser(NamedTuple):
    user_id: str
    username: str


class GogGameStats(NamedTuple):
    playtime_minutes: int
    last_played_at: datetime | None


class GogRelease(NamedTuple):
    """What GOG's catalog says about a product the user owns."""

    product_id: int
    title: str
    release_type: str
    visible_in_library: bool
    cover_url: str
    slug: str | None
    summary: str
    genres: list[str]


def gog_login_url() -> str:
    query = {
        "client_id": GOG_CLIENT_ID,
        "redirect_uri": GOG_REDIRECT_URI,
        "response_type": "code",
        "layout": "client2",
    }
    return f"{GOG_AUTH_URL}?{urlencode(query)}"


def gog_code_from(pasted: str) -> str | None:
    """The authorization code in the address GOG's sign-in ends on, or the bare code."""
    text = pasted.strip()
    if not text:
        return None
    if "://" not in text and "=" not in text and "/" not in text:
        return text
    codes = parse_qs(urlparse(text).query).get("code")
    return codes[0] if codes and codes[0] else None


def _tokens_from(body: dict[str, Any], now: float) -> GogTokens:
    try:
        return GogTokens(
            access_token=str(body["access_token"]),
            refresh_token=str(body["refresh_token"]),
            user_id=str(body["user_id"]),
            expires_at=now + float(body.get("expires_in") or 3600),
        )
    except KeyError as exc:
        raise GogAuthError(f"GOG's token answer lacks {exc}") from exc


def tokens_need_refresh(tokens: GogTokens, now: float) -> bool:
    return now >= tokens["expires_at"] - GOG_TOKEN_REFRESH_MARGIN_SECONDS


def _image_url(url_format: str | None) -> str:
    if not url_format:
        return ""
    return url_format.replace("{formatter}", "").replace("{ext}", "jpg")


def _localized(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("*") or value.get("en-US") or "")
    return str(value or "")


def release_from_gamesdb(product_id: int, body: dict[str, Any]) -> GogRelease:
    game = body.get("game") or {}
    vertical = game.get("vertical_cover") or {}
    genres = [_localized(genre.get("name")) for genre in game.get("genres") or []]
    return GogRelease(
        product_id=product_id,
        title=_localized(body.get("title")) or _localized(game.get("title")),
        release_type=str(body.get("type") or game.get("type") or ""),
        visible_in_library=bool(game.get("visible_in_library", True)),
        cover_url=_image_url(vertical.get("url_format")),
        slug=game.get("slug") or None,
        summary=_localized(game.get("summary")) or _localized(body.get("summary")),
        genres=[genre for genre in genres if genre],
    )


def _stats_entry(stats: Any) -> GogGameStats:
    # Each game's stats are keyed by the account's numeric id; empty means never played.
    values = next(iter(stats.values()), None) if isinstance(stats, dict) else None
    if not isinstance(values, dict):
        return GogGameStats(0, None)
    last_session = values.get("lastSession")
    last_played = None
    if last_session:
        try:
            last_played = datetime.fromisoformat(str(last_session))
        except ValueError:
            last_played = None
        if last_played is not None and last_played.tzinfo is None:
            last_played = last_played.replace(tzinfo=timezone.utc)
    return GogGameStats(int(values.get("playtime") or 0), last_played)


class GogService:
    async def _send(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        access_token: str | None = None,
    ) -> tuple[int, Any]:
        await _rate_limiter.acquire()
        headers = {"user-agent": f"RomM/{get_version()}"}
        if access_token:
            headers["authorization"] = f"Bearer {access_token}"
        try:
            res = await ctx_aiohttp_session.get().get(
                url,
                params=params,
                headers=headers,
                timeout=ClientTimeout(total=GOG_REQUEST_TIMEOUT_SECONDS),
                allow_redirects=False,
            )
            body = await res.read()
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise GogAPIError(f"GOG didn't answer: {exc}") from exc
        if not body:
            return res.status, None
        try:
            return res.status, json.loads(body)
        except json.JSONDecodeError:
            return res.status, None

    async def _token_request(self, params: dict[str, str], now: float) -> GogTokens:
        status, body = await self._send(
            GOG_TOKEN_URL,
            params={
                "client_id": GOG_CLIENT_ID,
                "client_secret": GOG_CLIENT_SECRET,
                **params,
            },
        )
        if status != 200 or not isinstance(body, dict):
            raise GogAuthError(f"GOG refused the sign-in (HTTP {status})")
        return _tokens_from(body, now)

    async def exchange_code(self, code: str, now: float) -> GogTokens:
        return await self._token_request(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": GOG_REDIRECT_URI,
            },
            now,
        )

    async def refresh(self, tokens: GogTokens, now: float) -> GogTokens:
        return await self._token_request(
            {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]},
            now,
        )

    async def _authorized(self, url: str, tokens: GogTokens) -> Any:
        status, body = await self._send(url, access_token=tokens["access_token"])
        if status in (401, 403):
            raise GogAuthError(f"GOG refused the account's token (HTTP {status})")
        if status != 200 or body is None:
            raise GogAPIError(f"GOG answered HTTP {status} for {url}")
        return body

    async def get_user(self, tokens: GogTokens) -> GogUser:
        body = await self._authorized(GOG_USER_DATA_URL, tokens)
        if not isinstance(body, dict) or not body.get("isLoggedIn"):
            raise GogAuthError("GOG says the account isn't signed in")
        return GogUser(
            user_id=str(body.get("userId") or tokens["user_id"]),
            username=str(body.get("username") or ""),
        )

    async def get_owned_ids(self, tokens: GogTokens) -> list[int]:
        body = await self._authorized(GOG_OWNED_GAMES_URL, tokens)
        owned = body.get("owned") if isinstance(body, dict) else None
        if not isinstance(owned, list):
            raise GogAPIError("GOG's owned games answer has no list")
        return sorted({int(product_id) for product_id in owned})

    async def get_stats(
        self, tokens: GogTokens, username: str
    ) -> dict[int, GogGameStats]:
        """Each played game's playtime, or an empty map when GOG won't share it."""
        stats: dict[int, GogGameStats] = {}
        url = GOG_GAMES_STATS_URL.format(username=username)
        for page in range(1, GOG_MAX_STATS_PAGES + 1):
            status, body = await self._send(
                url,
                params={"sort": "recent_playtime", "order": "desc", "page": str(page)},
                access_token=tokens["access_token"],
            )
            if status != 200 or not isinstance(body, dict):
                log.warning(f"GOG didn't share playtime (HTTP {status} on page {page})")
                return stats
            embedded = body.get("_embedded") or {}
            for item in embedded.get("items") or []:
                game = item.get("game") or {}
                if str(game.get("id") or "").isdigit():
                    stats[int(game["id"])] = _stats_entry(item.get("stats"))
            if page >= int(body.get("pages") or 1):
                return stats
        return stats

    async def get_release(self, product_id: int) -> GogRelease | None:
        """The catalog's record of a product, or None when it has none."""
        status, body = await self._send(GOG_GAMESDB_URL.format(id=product_id))
        if status == 404:
            return None
        if status != 200 or not isinstance(body, dict):
            raise GogAPIError(f"GOG's catalog answered HTTP {status} for {product_id}")
        return release_from_gamesdb(product_id, body)
