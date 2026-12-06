from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from tests.factories import make_platform, make_rom

from adapters.services.ea import EaAccount, EaAuthError, EaGame
from endpoints.responses.rom import storefront_copies
from handler.database import db_rom_handler, db_storefront_library_handler
from handler.ea_library_handler import (
    EA,
    EaLibraryError,
    link_ea_account,
    sync_ea_library,
    unlink_ea_account,
)
from handler.store_library import text_app_id
from models.platform import Platform
from models.rom import RomStorefront
from models.user import User
from utils.secret_box import unseal

REMID = "TUU6MTIzNDU2Nzg5MDpyZW1pZA"
ACCOUNT = EaAccount("1000123", "eafan")
GAME = EaGame(
    "Origin.OFR.50.0002694", "Mass Effect Legendary Edition", "https://x/c.jpg"
)


@pytest.fixture
def win() -> Platform:
    return make_platform("win")


@pytest.fixture
def ea():
    service = MagicMock()
    service.get_library = AsyncMock(return_value=(ACCOUNT, [], {"remid": REMID}))
    with patch("handler.ea_library_handler.EaService", return_value=service):
        yield service


async def test_a_bare_remid_is_checked_and_sealed(ea: MagicMock, admin_user: User):
    account = await link_ea_account(admin_user, f"  {REMID}  ")

    ea.get_library.assert_awaited_once_with({"remid": REMID})
    assert REMID not in account.sealed_tokens
    assert unseal(account.sealed_tokens)["cookies"] == {"remid": REMID}
    assert (account.account_id, account.username) == ("1000123", "eafan")


async def test_a_cookie_line_keeps_only_the_login_cookies(
    ea: MagicMock, admin_user: User
):
    await link_ea_account(admin_user, f"remid={REMID}; sid=abc; _ga=GA1.2")

    ea.get_library.assert_awaited_once_with({"remid": REMID, "sid": "abc"})


async def test_a_cookie_that_does_not_sign_in_is_refused(
    ea: MagicMock, admin_user: User
):
    ea.get_library.side_effect = EaAuthError("EA refused the saved login")

    with pytest.raises(EaLibraryError):
        await link_ea_account(admin_user, REMID)
    assert db_storefront_library_handler.get_account(admin_user.id, EA) is None


async def test_sync_adds_games_and_keeps_the_renewed_cookies(
    ea: MagicMock, admin_user: User, win: Platform
):
    await link_ea_account(admin_user, REMID)
    ea.get_library.return_value = (ACCOUNT, [GAME], {"remid": "renewed"})

    result = await sync_ea_library(admin_user)

    assert (result.owned, result.created) == (1, 1)
    rom = db_rom_handler.get_rom(result.new_rom_ids[0])
    assert rom is not None
    assert rom.storefront == RomStorefront.EA
    [copy] = storefront_copies(rom, admin_user.id)
    assert copy.app_id == text_app_id(GAME.offer_id)
    assert copy.launch_url == ("origin2://game/launch?offerIds=Origin.OFR.50.0002694")
    account = db_storefront_library_handler.get_account(admin_user.id, EA)
    assert account is not None
    assert unseal(account.sealed_tokens)["cookies"] == {"remid": "renewed"}


async def test_sync_links_a_game_already_in_the_library(
    ea: MagicMock, admin_user: User, win: Platform
):
    steam_rom = make_rom(
        win, "Mass Effect (steam-1328670)", name="Mass Effect Legendary Edition"
    )
    await link_ea_account(admin_user, REMID)
    ea.get_library.return_value = (ACCOUNT, [GAME], {"remid": REMID})

    result = await sync_ea_library(admin_user)

    assert (result.created, result.linked) == (0, 1)
    assert db_storefront_library_handler.get_rom_ids_by_app_id(
        EA, [text_app_id(GAME.offer_id)]
    ) == {text_app_id(GAME.offer_id): steam_rom.id}


async def test_a_refused_cookie_asks_to_sign_in_again(
    ea: MagicMock, admin_user: User, win: Platform
):
    await link_ea_account(admin_user, REMID)
    ea.get_library.side_effect = EaAuthError("EA refused the saved login")

    with pytest.raises(EaLibraryError) as raised:
        await sync_ea_library(admin_user)
    assert raised.value.needs_sign_in


async def test_unlinking_forgets_the_account_and_its_games(
    ea: MagicMock, admin_user: User, win: Platform
):
    await link_ea_account(admin_user, REMID)
    ea.get_library.return_value = (ACCOUNT, [GAME], {"remid": REMID})
    await sync_ea_library(admin_user)

    unlink_ea_account(admin_user)

    assert db_storefront_library_handler.get_account(admin_user.id, EA) is None
    assert not db_storefront_library_handler.get_owned_app_ids(admin_user.id, EA)


async def test_sync_without_an_account_fails(ea: MagicMock, admin_user: User):
    with pytest.raises(EaLibraryError):
        await sync_ea_library(admin_user)
