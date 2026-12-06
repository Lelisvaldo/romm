"""The Battle.net account site's game list, read the way Playnite reads it.

Blizzard's public API doesn't list an account's games. The account site does,
for a browser signed in to it, so RomM either reads the list the user pasted
or signs in with the user's saved Battle.net login cookie.
"""

import json
from http.cookies import SimpleCookie
from typing import Any, Final, NamedTuple

import aiohttp
from aiohttp.client import ClientTimeout
from yarl import URL

from logger.logger import log

BATTLENET_GAMES_URL: Final = "https://account.battle.net/api/games-and-subs"
# Opening the account settings trades the login cookie for a site session.
BATTLENET_SESSION_URL: Final = (
    "https://account.battle.net/oauth2/authorization/account-settings"
)
# The long-lived login cookie Battle.net sets on all its sites.
BATTLENET_LOGIN_COOKIE: Final = "BA-tassadar"
BATTLENET_LAUNCH_URL: Final = "battlenet://{product}"
BATTLENET_STORE_URL: Final = "https://shop.battle.net/"
BATTLENET_REQUEST_TIMEOUT_SECONDS: Final = 30
BATTLENET_USER_AGENT: Final = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Title ids the account site reports, with the launcher's product code and the
# name stores know the game by, from Playnite's Battle.net catalog.
BATTLENET_TITLES: Final[dict[int, tuple[str, str]]] = {
    5730135: ("WoW", "World of Warcraft"),
    17459: ("D3", "Diablo III"),
    21298: ("S2", "StarCraft II"),
    21297: ("S1", "StarCraft: Remastered"),
    1465140039: ("WTCG", "Hearthstone"),
    1214607983: ("Hero", "Heroes of the Storm"),
    5272175: ("Pro", "Overwatch 2"),
    1447645266: ("VIPR", "Call of Duty: Black Ops 4"),
    1329875278: ("ODIN", "Call of Duty: Modern Warfare"),
    22323: ("W3", "Warcraft III: Reforged"),
    1279351378: ("LAZR", "Call of Duty: Modern Warfare 2 Campaign Remastered"),
    1514493267: ("ZEUS", "Call of Duty: Black Ops Cold War"),
    1464615513: ("WLBY", "Crash Bandicoot 4: It's About Time"),
    5198665: ("OSI", "Diablo II: Resurrected"),
    1381257807: ("RTRO", "Blizzard Arcade Collection"),
    1179603525: ("FORE", "Call of Duty: Vanguard"),
    1095647827: ("ANBS", "Diablo Immortal"),
    1096108883: ("AUKS", "Call of Duty: Modern Warfare II"),
    4613486: ("Fen", "Diablo IV"),
    1146246220: ("D1", "Diablo"),
    5714258: ("W1R", "Warcraft: Remastered"),
    5714514: ("W2R", "Warcraft II: Remastered"),
    1463898673: ("W1", "Warcraft: Orcs & Humans"),
    1462911566: ("W2", "Warcraft II: Battle.net Edition"),
    4674137: ("GRY", "Warcraft Rumble"),
    1095911763: ("ARIS", "Doom: The Dark Ages"),
    1396920146: ("SCOR", "Sea of Thieves"),
    4280907: ("ARK", "The Outer Worlds 2"),
    1279414849: ("LBRA", "Tony Hawk's Pro Skater 3 + 4"),
}


class BattlenetAuthError(Exception):
    """Battle.net refused the saved login, so the user has to sign in again."""


class BattlenetAPIError(Exception):
    """Battle.net didn't answer, or answered something unreadable."""


class BattlenetTitle(NamedTuple):
    title_id: int
    name: str
    # The launcher's product code, when RomM knows the title.
    product: str | None


def titles_from(body: Any) -> list[BattlenetTitle]:
    """The games in a games-and-subs answer, one per title.

    Raises:
        BattlenetAPIError: The answer isn't a games-and-subs list.
    """
    if not isinstance(body, dict) or not isinstance(body.get("gameAccounts"), list):
        raise BattlenetAPIError("That isn't the game list from account.battle.net")
    titles: dict[int, BattlenetTitle] = {}
    for account in body["gameAccounts"]:
        try:
            title_id = int(account["titleId"])
        except KeyError, TypeError, ValueError:
            continue
        product, name = BATTLENET_TITLES.get(title_id, (None, ""))
        name = name or str(account.get("localizedGameName") or "").strip()
        # A title can hold several game accounts, like two WoW licences.
        if name and title_id not in titles:
            titles[title_id] = BattlenetTitle(title_id, name, product)
    return list(titles.values())


def parse_pasted_list(pasted: str) -> list[BattlenetTitle] | None:
    """The games in a pasted games-and-subs page, or None when it isn't JSON."""
    try:
        body = json.loads(pasted)
    except ValueError:
        return None
    return titles_from(body)


class BattlenetService:
    async def get_titles(self, login_cookie: str) -> tuple[list[BattlenetTitle], str]:
        """The account's games, and the login cookie to keep for next time.

        Raises:
            BattlenetAuthError: The cookie no longer signs in.
            BattlenetAPIError: Battle.net didn't answer with the list.
        """
        cookie: SimpleCookie = SimpleCookie()
        cookie[BATTLENET_LOGIN_COOKIE] = login_cookie
        cookie[BATTLENET_LOGIN_COOKIE]["domain"] = ".battle.net"
        cookie[BATTLENET_LOGIN_COOKIE]["path"] = "/"
        jar = aiohttp.CookieJar()
        jar.update_cookies(cookie, URL(BATTLENET_GAMES_URL))
        timeout = ClientTimeout(total=BATTLENET_REQUEST_TIMEOUT_SECONDS)
        try:
            async with aiohttp.ClientSession(
                cookie_jar=jar,
                headers={"user-agent": BATTLENET_USER_AGENT},
                timeout=timeout,
            ) as session:
                async with session.get(BATTLENET_SESSION_URL) as res:
                    await res.read()
                    log.debug(
                        f"Battle.net session answered HTTP {res.status} on "
                        f"{res.url.host}{res.url.path}"
                    )
                async with session.get(
                    BATTLENET_GAMES_URL, headers={"accept": "application/json"}
                ) as res:
                    status = res.status
                    body = await res.read()
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise BattlenetAPIError(f"Battle.net didn't answer: {exc}") from exc

        if status in (401, 403):
            raise BattlenetAuthError(
                f"Battle.net refused the saved login (HTTP {status})"
            )
        if status != 200:
            raise BattlenetAPIError(f"Battle.net answered HTTP {status} for the games")
        try:
            titles = titles_from(json.loads(body))
        except ValueError as exc:
            # A login page instead of JSON means the session didn't open.
            raise BattlenetAuthError("Battle.net asked to sign in again") from exc

        renewed = next(
            (
                morsel.value
                for morsel in jar
                if morsel.key == BATTLENET_LOGIN_COOKIE and morsel.value
            ),
            login_cookie,
        )
        return titles, renewed
