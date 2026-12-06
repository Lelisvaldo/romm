import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from tests.factories import make_platform, make_rom

from adapters.services.battlenet import BattlenetAuthError, BattlenetTitle
from endpoints.responses.rom import storefront_copies
from handler.battlenet_library_handler import (
    BATTLENET,
    BattlenetLibraryError,
    link_battlenet_account,
    sync_battlenet_library,
    unlink_battlenet_account,
)
from handler.database import db_rom_handler, db_storefront_library_handler
from models.platform import Platform
from models.rom import RomStorefront
from models.user import User
from utils.secret_box import unseal

COOKIE = "EU-0123456789abcdef-123456"
PASTED_LIST = json.dumps(
    {
        "gameAccounts": [
            {"titleId": 4613486, "localizedGameName": "Diablo IV"},
            {"titleId": 5272175, "localizedGameName": "Overwatch 2"},
        ]
    }
)


@pytest.fixture
def win() -> Platform:
    return make_platform("win")


@pytest.fixture
def battlenet():
    service = MagicMock()
    service.get_titles = AsyncMock(return_value=([], COOKIE))
    with patch(
        "handler.battlenet_library_handler.BattlenetService", return_value=service
    ):
        yield service


async def test_a_cookie_is_checked_and_sealed(battlenet: MagicMock, admin_user: User):
    account = await link_battlenet_account(admin_user, f"  {COOKIE}  ")

    battlenet.get_titles.assert_awaited_once_with(COOKIE)
    assert COOKIE not in account.sealed_tokens
    assert unseal(account.sealed_tokens)["cookie"] == COOKIE


async def test_a_cookie_that_does_not_sign_in_is_refused(
    battlenet: MagicMock, admin_user: User
):
    battlenet.get_titles.side_effect = BattlenetAuthError("Battle.net refused")

    with pytest.raises(BattlenetLibraryError):
        await link_battlenet_account(admin_user, COOKIE)
    assert db_storefront_library_handler.get_account(admin_user.id, BATTLENET) is None


async def test_a_pasted_list_is_imported_without_signing_in(
    battlenet: MagicMock, admin_user: User, win: Platform
):
    await link_battlenet_account(admin_user, PASTED_LIST)
    result = await sync_battlenet_library(admin_user)

    battlenet.get_titles.assert_not_awaited()
    assert (result.owned, result.created) == (2, 2)
    rom = db_rom_handler.get_rom(result.new_rom_ids[0])
    assert rom is not None
    assert rom.storefront == RomStorefront.BATTLENET
    [copy] = storefront_copies(rom, admin_user.id)
    assert copy.launch_url in ("battlenet://Fen", "battlenet://Pro")
    assert copy.store_url == "https://shop.battle.net/"


async def test_a_pasted_classic_list_is_refused_and_keeps_nothing(
    battlenet: MagicMock, admin_user: User
):
    with pytest.raises(BattlenetLibraryError):
        await link_battlenet_account(
            admin_user, json.dumps({"classicGames": [{"cdKeys": ["KEY"]}]})
        )
    assert db_storefront_library_handler.get_account(admin_user.id, BATTLENET) is None


async def test_sync_signs_in_and_keeps_the_renewed_cookie(
    battlenet: MagicMock, admin_user: User, win: Platform
):
    steam_rom = make_rom(win, "Diablo IV (steam-2344520)", name="Diablo IV")
    await link_battlenet_account(admin_user, COOKIE)
    battlenet.get_titles.return_value = (
        [BattlenetTitle(4613486, "Diablo IV", "Fen")],
        "renewed",
    )

    result = await sync_battlenet_library(admin_user)

    assert (result.created, result.linked) == (0, 1)
    assert db_storefront_library_handler.get_rom_ids_by_app_id(
        BATTLENET, [4613486]
    ) == {4613486: steam_rom.id}
    account = db_storefront_library_handler.get_account(admin_user.id, BATTLENET)
    assert account is not None
    assert unseal(account.sealed_tokens)["cookie"] == "renewed"


async def test_a_refused_cookie_asks_to_sign_in_again(
    battlenet: MagicMock, admin_user: User, win: Platform
):
    await link_battlenet_account(admin_user, COOKIE)
    battlenet.get_titles.side_effect = BattlenetAuthError("Battle.net refused")

    with pytest.raises(BattlenetLibraryError) as raised:
        await sync_battlenet_library(admin_user)
    assert raised.value.needs_sign_in


async def test_unlinking_forgets_the_account_and_its_games(
    battlenet: MagicMock, admin_user: User, win: Platform
):
    await link_battlenet_account(admin_user, PASTED_LIST)
    await sync_battlenet_library(admin_user)

    unlink_battlenet_account(admin_user)

    assert db_storefront_library_handler.get_account(admin_user.id, BATTLENET) is None
    assert not db_storefront_library_handler.get_owned_app_ids(admin_user.id, BATTLENET)


async def test_sync_without_an_account_fails(battlenet: MagicMock, admin_user: User):
    with pytest.raises(BattlenetLibraryError):
        await sync_battlenet_library(admin_user)
