"""Epic Games' account, library and catalog APIs, as legendary and Heroic use them."""

import json
import re
from datetime import datetime
from typing import Any, Final, NamedTuple, TypedDict
from urllib.parse import quote

import aiohttp
from aiohttp.client import ClientTimeout

from logger.logger import log
from utils.context import ctx_aiohttp_session
from utils.rate_limiter import RateLimiter

# The Epic Games Launcher's public client, which legendary ships as well.
EPIC_CLIENT_ID: Final = "34a02cf8f4414e29b15921876da36f9a"
EPIC_CLIENT_SECRET: Final = "daafbccc737745039dffe53d94fc76cf"
EPIC_REDIRECT_URL: Final = (
    "https://www.epicgames.com/id/api/redirect"
    f"?clientId={EPIC_CLIENT_ID}&responseType=code"
)
EPIC_LOGIN_URL: Final = "https://www.epicgames.com/id/login?redirectUrl=" + quote(
    EPIC_REDIRECT_URL, safe=""
)
EPIC_TOKEN_URL: Final = (
    "https://account-public-service-prod03.ol.epicgames.com/account/api/oauth/token"
)
EPIC_LIBRARY_URL: Final = (
    "https://library-service.live.use1a.on.epicgames.com/library/api/public/items"
)
EPIC_PLAYTIME_URL: Final = (
    "https://library-service.live.use1a.on.epicgames.com"
    "/library/api/public/playtime/account/{account_id}/all"
)
EPIC_CATALOG_URL: Final = (
    "https://catalog-public-service-prod06.ol.epicgames.com"
    "/catalog/api/shared/namespace/{namespace}/bulk/items"
)
EPIC_LAUNCH_URL: Final = "com.epicgames.launcher://apps/{ref}?action=launch&silent=true"
EPIC_STORE_URL: Final = "https://store.epicgames.com/p/{slug}"
EPIC_USER_AGENT: Final = (
    "UELauncher/11.0.1-14907503+++Portal+Release-Live " "Windows/10.0.19041.1.256.64bit"
)
EPIC_REQUEST_TIMEOUT_SECONDS: Final = 30
# The library pages its list; this bounds a broken cursor.
EPIC_MAX_LIBRARY_PAGES: Final = 200
# Refresh a little early so a token never expires mid-sync.
EPIC_TOKEN_REFRESH_MARGIN_SECONDS: Final = 120
# Box art in the portrait shape the gallery shows, best first.
EPIC_COVER_TYPES: Final = ("DieselGameBoxTall", "OfferImageTall", "DieselGameBox")

_CODE_RE: Final = re.compile(r"\b[0-9a-f]{32}\b")
_rate_limiter = RateLimiter(4)


class EpicAuthError(Exception):
    """Epic refused the code or token, so the user has to sign in again."""


class EpicAPIError(Exception):
    """Epic didn't answer, or answered something unreadable."""


class EpicTokens(TypedDict):
    access_token: str
    refresh_token: str
    account_id: str
    display_name: str
    # Unix time the access token stops working.
    expires_at: float


class EpicLibraryItem(NamedTuple):
    namespace: str
    catalog_item_id: str
    app_name: str

    @property
    def launch_ref(self) -> str:
        return f"{self.namespace}:{self.catalog_item_id}:{self.app_name}"


class EpicCatalogItem(NamedTuple):
    title: str
    is_game: bool
    cover_url: str
    slug: str | None


def epic_code_from(pasted: str) -> str | None:
    """The authorization code in what Epic's redirect page shows, or the bare code."""
    text = pasted.strip()
    if not text:
        return None
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        body = None
    if isinstance(body, dict) and body.get("authorizationCode"):
        return str(body["authorizationCode"])
    match = _CODE_RE.search(text)
    return match.group(0) if match else None


def _epoch(value: Any, fallback: float) -> float:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return fallback


def _tokens_from(body: dict[str, Any], now: float) -> EpicTokens:
    try:
        return EpicTokens(
            access_token=str(body["access_token"]),
            refresh_token=str(body["refresh_token"]),
            account_id=str(body["account_id"]),
            display_name=str(body.get("displayName") or ""),
            expires_at=_epoch(
                body.get("expires_at"), now + float(body.get("expires_in") or 3600)
            ),
        )
    except KeyError as exc:
        raise EpicAuthError(f"Epic's token answer lacks {exc}") from exc


def tokens_need_refresh(tokens: EpicTokens, now: float) -> bool:
    return now >= tokens["expires_at"] - EPIC_TOKEN_REFRESH_MARGIN_SECONDS


def catalog_item_from(body: dict[str, Any]) -> EpicCatalogItem:
    """The parts of a catalog record the library import reads."""
    categories = {
        str(category.get("path") or "") for category in body.get("categories") or []
    }
    images = {
        image.get("type"): image.get("url") for image in body.get("keyImages") or []
    }
    cover = next((images[kind] for kind in EPIC_COVER_TYPES if images.get(kind)), "")
    attributes = body.get("customAttributes") or {}
    slug = (attributes.get("com.epicgames.app.productSlug") or {}).get("value")
    return EpicCatalogItem(
        title=str(body.get("title") or ""),
        is_game="games" in categories
        and "digitalextras" not in categories
        and not body.get("mainGameItem"),
        cover_url=str(cover or ""),
        slug=str(slug).strip("/") or None if slug else None,
    )


class EpicService:
    async def _send(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        data: dict[str, str] | None = None,
        access_token: str | None = None,
        basic: bool = False,
    ) -> tuple[int, Any]:
        await _rate_limiter.acquire()
        headers = {"user-agent": EPIC_USER_AGENT}
        if access_token:
            headers["authorization"] = f"bearer {access_token}"
        auth = aiohttp.BasicAuth(EPIC_CLIENT_ID, EPIC_CLIENT_SECRET) if basic else None
        try:
            res = await ctx_aiohttp_session.get().request(
                method,
                url,
                params=params,
                data=data,
                headers=headers,
                auth=auth,
                timeout=ClientTimeout(total=EPIC_REQUEST_TIMEOUT_SECONDS),
                allow_redirects=False,
            )
            body = await res.read()
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise EpicAPIError(f"Epic didn't answer: {exc}") from exc
        if not body:
            return res.status, None
        try:
            return res.status, json.loads(body)
        except json.JSONDecodeError:
            return res.status, None

    async def _token_request(self, data: dict[str, str], now: float) -> EpicTokens:
        status, body = await self._send(
            "POST", EPIC_TOKEN_URL, data={**data, "token_type": "eg1"}, basic=True
        )
        if status != 200 or not isinstance(body, dict):
            message = body.get("errorMessage") if isinstance(body, dict) else None
            raise EpicAuthError(
                f"Epic refused the sign-in (HTTP {status})"
                + (f": {message}" if message else "")
            )
        return _tokens_from(body, now)

    async def exchange_code(self, code: str, now: float) -> EpicTokens:
        return await self._token_request(
            {"grant_type": "authorization_code", "code": code}, now
        )

    async def refresh(self, tokens: EpicTokens, now: float) -> EpicTokens:
        return await self._token_request(
            {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]},
            now,
        )

    async def _authorized(
        self, url: str, tokens: EpicTokens, params: dict[str, str] | None = None
    ) -> Any:
        status, body = await self._send(
            "GET", url, params=params, access_token=tokens["access_token"]
        )
        if status in (401, 403):
            raise EpicAuthError(f"Epic refused the account's token (HTTP {status})")
        if status != 200 or body is None:
            raise EpicAPIError(f"Epic answered HTTP {status} for {url}")
        return body

    async def get_library(self, tokens: EpicTokens) -> list[EpicLibraryItem]:
        """Every item the account owns, apart from private test builds."""
        items: list[EpicLibraryItem] = []
        cursor: str | None = None
        for _ in range(EPIC_MAX_LIBRARY_PAGES):
            params = {"includeMetadata": "true"}
            if cursor:
                params["cursor"] = cursor
            body = await self._authorized(EPIC_LIBRARY_URL, tokens, params)
            for record in body.get("records") or []:
                if not record.get("appName") or record.get("sandboxType") == "PRIVATE":
                    continue
                items.append(
                    EpicLibraryItem(
                        namespace=str(record.get("namespace") or ""),
                        catalog_item_id=str(record.get("catalogItemId") or ""),
                        app_name=str(record["appName"]),
                    )
                )
            cursor = (body.get("responseMetadata") or {}).get("nextCursor")
            if not cursor:
                break
        return items

    async def get_playtime(self, tokens: EpicTokens) -> dict[str, int]:
        """Minutes played per app name, or an empty map when Epic won't share it."""
        url = EPIC_PLAYTIME_URL.format(account_id=tokens["account_id"])
        status, body = await self._send("GET", url, access_token=tokens["access_token"])
        if status != 200 or not isinstance(body, list):
            log.warning(f"Epic didn't share playtime (HTTP {status})")
            return {}
        return {
            str(entry["artifactId"]): int(entry.get("totalTime") or 0) // 60
            for entry in body
            if isinstance(entry, dict) and entry.get("artifactId")
        }

    async def get_catalog_item(
        self, tokens: EpicTokens, item: EpicLibraryItem
    ) -> EpicCatalogItem | None:
        """The catalog's record of an owned item, or None when it has none."""
        body = await self._authorized(
            EPIC_CATALOG_URL.format(namespace=item.namespace),
            tokens,
            {
                "id": item.catalog_item_id,
                "includeDLCDetails": "true",
                "includeMainGameDetails": "true",
                "country": "US",
                "locale": "en-US",
            },
        )
        record = body.get(item.catalog_item_id) if isinstance(body, dict) else None
        return catalog_item_from(record) if isinstance(record, dict) else None
