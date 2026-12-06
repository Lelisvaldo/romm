import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from tests.factories import make_platform

from adapters.services.ubisoft import UbisoftAccount, UbisoftAuthError, UbisoftGame
from endpoints.responses.rom import storefront_copies
from handler.database import db_rom_handler, db_storefront_library_handler
from handler.store_library import text_app_id
from handler.ubisoft_library_handler import (
    UBISOFT,
    UbisoftLibraryError,
    link_ubisoft_account,
    sync_ubisoft_library,
    unlink_ubisoft_account,
)
from models.platform import Platform
from models.rom import RomStorefront
from models.user import User
from utils.secret_box import unseal

TICKET = "ew0KICAidmVyIjogIjEiLA0KICAiYWlkIjog"
ACCOUNT = UbisoftAccount("0f2c-user", "ubifan")
GAME = UbisoftGame("5c6b2e0e-game", "Far Cry 5")


@pytest.fixture
def win() -> Platform:
    return make_platform("win")


@pytest.fixture
def ubisoft():
    service = MagicMock()
    service.get_library = AsyncMock(return_value=(ACCOUNT, [], TICKET))
    with patch("handler.ubisoft_library_handler.UbisoftService", return_value=service):
        yield service


async def test_pasted_login_data_is_checked_and_sealed(
    ubisoft: MagicMock, admin_user: User
):
    pasted = json.dumps({"ticket": "short", "rememberMeTicket": TICKET})

    account = await link_ubisoft_account(admin_user, pasted)

    ubisoft.get_library.assert_awaited_once_with(TICKET)
    assert TICKET not in account.sealed_tokens
    assert unseal(account.sealed_tokens)["remember_me"] == TICKET
    assert (account.account_id, account.username) == ("0f2c-user", "ubifan")


async def test_a_bare_ticket_is_accepted(ubisoft: MagicMock, admin_user: User):
    await link_ubisoft_account(admin_user, f" {TICKET} ")

    ubisoft.get_library.assert_awaited_once_with(TICKET)


async def test_a_ticket_that_does_not_sign_in_is_refused(
    ubisoft: MagicMock, admin_user: User
):
    ubisoft.get_library.side_effect = UbisoftAuthError("Ubisoft refused")

    with pytest.raises(UbisoftLibraryError):
        await link_ubisoft_account(admin_user, TICKET)
    assert db_storefront_library_handler.get_account(admin_user.id, UBISOFT) is None


async def test_sync_adds_games_and_keeps_the_renewed_ticket(
    ubisoft: MagicMock, admin_user: User, win: Platform
):
    await link_ubisoft_account(admin_user, TICKET)
    ubisoft.get_library.return_value = (ACCOUNT, [GAME], "renewed")

    result = await sync_ubisoft_library(admin_user)

    assert (result.owned, result.created) == (1, 1)
    rom = db_rom_handler.get_rom(result.new_rom_ids[0])
    assert rom is not None
    assert rom.storefront == RomStorefront.UBISOFT
    [copy] = storefront_copies(rom, admin_user.id)
    assert copy.app_id == text_app_id(GAME.game_id)
    assert copy.launch_url == ""
    assert copy.store_url == "https://store.ubisoft.com/"
    account = db_storefront_library_handler.get_account(admin_user.id, UBISOFT)
    assert account is not None
    assert unseal(account.sealed_tokens)["remember_me"] == "renewed"


async def test_a_refused_ticket_asks_to_sign_in_again(
    ubisoft: MagicMock, admin_user: User, win: Platform
):
    await link_ubisoft_account(admin_user, TICKET)
    ubisoft.get_library.side_effect = UbisoftAuthError("Ubisoft refused")

    with pytest.raises(UbisoftLibraryError) as raised:
        await sync_ubisoft_library(admin_user)
    assert raised.value.needs_sign_in


async def test_unlinking_forgets_the_account(
    ubisoft: MagicMock, admin_user: User, win: Platform
):
    await link_ubisoft_account(admin_user, TICKET)

    unlink_ubisoft_account(admin_user)

    assert db_storefront_library_handler.get_account(admin_user.id, UBISOFT) is None
