from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from tests.factories import make_platform, make_rom

from adapters.services.xbox import XboxAuthError, XboxSession, XboxTitle
from endpoints.responses.rom import storefront_copies
from handler.database import db_rom_handler, db_storefront_library_handler
from handler.xbox_library_handler import (
    XBOX,
    XboxLibraryError,
    link_xbox_account,
    sync_xbox_library,
    unlink_xbox_account,
)
from models.platform import Platform
from models.rom import RomStorefront
from models.user import User
from utils.secret_box import unseal

PASTED = "https://login.live.com/oauth20_desktop.srf?code=the-code&lc=1046"
SESSION = XboxSession(xuid="2533", gamertag="Lelis", authorization="XBL3.0 x=u;t")
PLAYED = datetime(2024, 3, 1, tzinfo=timezone.utc)


def _title(title_id: int, name: str) -> XboxTitle:
    return XboxTitle(
        title_id=title_id,
        name=name,
        pfn=f"Pub.{title_id}_abc",
        cover_url=f"https://store-images/{title_id}.jpg",
        last_played_at=PLAYED,
    )


@pytest.fixture
def win() -> Platform:
    return make_platform("win")


@pytest.fixture
def xbox():
    service = MagicMock()
    service.sign_in = AsyncMock(return_value=({"refresh_token": "r1"}, SESSION))
    service.resume = AsyncMock(return_value=({"refresh_token": "r2"}, SESSION))
    service.get_titles = AsyncMock(return_value=[])
    service.get_minutes_played = AsyncMock(return_value={})
    with patch("handler.xbox_library_handler.XboxService", return_value=service):
        yield service


@pytest.fixture
async def xbox_user(xbox: MagicMock, admin_user: User) -> User:
    await link_xbox_account(admin_user, PASTED)
    return admin_user


async def test_linking_seals_the_refresh_token(xbox: MagicMock, admin_user: User):
    account = await link_xbox_account(admin_user, PASTED)

    assert xbox.sign_in.await_args.args[0] == "the-code"
    assert (account.account_id, account.username) == ("2533", "Lelis")
    assert "r1" not in account.sealed_tokens
    assert unseal(account.sealed_tokens)["refresh_token"] == "r1"


async def test_a_refused_code_is_a_library_error(xbox: MagicMock, admin_user: User):
    xbox.sign_in.side_effect = XboxAuthError("Microsoft refused the sign-in")

    with pytest.raises(XboxLibraryError):
        await link_xbox_account(admin_user, PASTED)


async def test_a_paste_without_a_code_is_refused(xbox: MagicMock, admin_user: User):
    with pytest.raises(XboxLibraryError):
        await link_xbox_account(admin_user, "https://login.live.com/")


async def test_sync_adds_store_only_games_with_playtime(
    xbox: MagicMock, xbox_user: User, win: Platform
):
    xbox.get_titles.return_value = [_title(1659804324, "Forza Horizon 5")]
    xbox.get_minutes_played.return_value = {1659804324: 300}

    result = await sync_xbox_library(xbox_user)

    assert (result.owned, result.created) == (1, 1)
    [rom_id] = result.new_rom_ids
    rom = db_rom_handler.get_rom(rom_id)
    assert rom is not None
    assert rom.storefront == RomStorefront.XBOX
    assert rom.url_cover == "https://store-images/1659804324.jpg"
    [copy] = storefront_copies(rom, xbox_user.id)
    assert (copy.storefront, copy.app_id, copy.playtime_minutes) == (
        "xbox",
        1659804324,
        300,
    )
    assert copy.last_played_at == PLAYED
    assert copy.launch_url == "ms-windows-store://pdp/?PFN=Pub.1659804324_abc"


async def test_sync_stores_the_rotated_refresh_token(
    xbox: MagicMock, xbox_user: User, win: Platform
):
    await sync_xbox_library(xbox_user)

    account = db_storefront_library_handler.get_account(xbox_user.id, XBOX)
    assert account is not None
    assert unseal(account.sealed_tokens)["refresh_token"] == "r2"


async def test_sync_puts_a_game_owned_on_steam_too_on_its_rom(
    xbox: MagicMock, xbox_user: User, win: Platform
):
    steam_rom = make_rom(win, "Halo Infinite (steam-1240440)", name="Halo Infinite")
    xbox.get_titles.return_value = [_title(7, "Halo Infinite")]

    result = await sync_xbox_library(xbox_user)

    assert (result.created, result.linked) == (0, 1)
    assert db_storefront_library_handler.get_rom_ids_by_app_id(XBOX, [7]) == {
        7: steam_rom.id
    }


async def test_a_refused_refresh_asks_to_sign_in_again(
    xbox: MagicMock, xbox_user: User, win: Platform
):
    xbox.resume.side_effect = XboxAuthError("Microsoft refused the sign-in")

    with pytest.raises(XboxLibraryError, match="Sign in to Xbox again"):
        await sync_xbox_library(xbox_user)


async def test_unlinking_forgets_the_account_and_its_games(
    xbox: MagicMock, xbox_user: User, win: Platform
):
    xbox.get_titles.return_value = [_title(7, "Halo Infinite")]
    await sync_xbox_library(xbox_user)

    unlink_xbox_account(xbox_user)

    assert db_storefront_library_handler.get_account(xbox_user.id, XBOX) is None
    assert not db_storefront_library_handler.get_owned_app_ids(xbox_user.id, XBOX)


async def test_sync_without_an_account_fails(xbox: MagicMock, admin_user: User):
    with pytest.raises(XboxLibraryError):
        await sync_xbox_library(admin_user)
