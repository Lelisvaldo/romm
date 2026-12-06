from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from tests.factories import make_platform, make_rom

from adapters.services.epic import (
    EpicAuthError,
    EpicCatalogItem,
    EpicLibraryItem,
)
from endpoints.responses.rom import storefront_copies
from handler.database import db_rom_handler, db_storefront_library_handler
from handler.epic_library_handler import (
    EPIC,
    EpicLibraryError,
    link_epic_account,
    sync_epic_library,
    unlink_epic_account,
)
from handler.store_library import text_app_id
from models.platform import Platform
from models.rom import RomStorefront
from models.user import User
from utils.secret_box import unseal

CODE = "0123456789abcdef0123456789abcdef"
PASTED = f'{{"authorizationCode":"{CODE}"}}'


def _tokens(expires_at: float = 10**12) -> dict[str, object]:
    return {
        "access_token": "access",
        "refresh_token": "refresh",
        "account_id": "acc1",
        "display_name": "lelis",
        "expires_at": expires_at,
    }


def _item(name: str, namespace: str | None = None) -> EpicLibraryItem:
    return EpicLibraryItem(namespace or f"ns-{name}", f"cat-{name}", name)


def _game(title: str, is_game: bool = True) -> EpicCatalogItem:
    return EpicCatalogItem(
        title=title, is_game=is_game, cover_url=f"https://cdn/{title}.jpg", slug=None
    )


@pytest.fixture
def win() -> Platform:
    return make_platform("win")


@pytest.fixture
def epic():
    service = MagicMock()
    service.exchange_code = AsyncMock(return_value=_tokens())
    service.refresh = AsyncMock(return_value=_tokens())
    service.get_library = AsyncMock(return_value=[])
    service.get_playtime = AsyncMock(return_value={})
    service.get_catalog_item = AsyncMock(return_value=None)
    with patch("handler.epic_library_handler.EpicService", return_value=service):
        yield service


@pytest.fixture
async def epic_user(epic: MagicMock, admin_user: User) -> User:
    await link_epic_account(admin_user, PASTED)
    return admin_user


def test_app_ids_are_stable_and_fit_a_bigint():
    assert text_app_id("cat-1") == text_app_id("cat-1")
    assert text_app_id("cat-1") != text_app_id("cat-2")
    assert 0 <= text_app_id("cat-1") < 2**63


async def test_linking_seals_the_tokens(epic: MagicMock, admin_user: User):
    account = await link_epic_account(admin_user, PASTED)

    assert epic.exchange_code.await_args.args[0] == CODE
    assert (account.account_id, account.username) == ("acc1", "lelis")
    assert "refresh" not in account.sealed_tokens
    assert unseal(account.sealed_tokens)["refresh_token"] == "refresh"


async def test_a_refused_code_is_a_library_error(epic: MagicMock, admin_user: User):
    epic.exchange_code.side_effect = EpicAuthError("Epic refused the sign-in")

    with pytest.raises(EpicLibraryError):
        await link_epic_account(admin_user, PASTED)


async def test_a_paste_without_a_code_is_refused(epic: MagicMock, admin_user: User):
    with pytest.raises(EpicLibraryError):
        await link_epic_account(admin_user, "https://www.epicgames.com/")


async def test_sync_adds_store_only_games_and_skips_the_rest(
    epic: MagicMock, epic_user: User, win: Platform
):
    epic.get_library.return_value = [_item("Fern"), _item("FernDLC"), _item("Fern")]
    epic.get_catalog_item.side_effect = lambda tokens, item: {
        "Fern": _game("Control"),
        "FernDLC": _game("Control: The Foundation", is_game=False),
    }.get(item.app_name)
    epic.get_playtime.return_value = {"Fern": 95}

    result = await sync_epic_library(epic_user)

    assert (result.owned, result.created, result.skipped) == (1, 1, 1)
    [rom_id] = result.new_rom_ids
    rom = db_rom_handler.get_rom(rom_id)
    assert rom is not None
    assert rom.storefront == RomStorefront.EPIC
    assert rom.name == "Control"
    assert rom.url_cover == "https://cdn/Control.jpg"
    [copy] = storefront_copies(rom, epic_user.id)
    assert (copy.storefront, copy.playtime_minutes) == ("epic", 95)
    assert copy.app_id == text_app_id("cat-Fern")
    assert copy.launch_url == (
        "com.epicgames.launcher://apps/ns-Fern%3Acat-Fern%3AFern"
        "?action=launch&silent=true"
    )
    assert copy.store_url == "https://store.epicgames.com/"


async def test_bonus_content_named_after_its_game_is_skipped(
    epic: MagicMock, epic_user: User, win: Platform
):
    titles = {
        "Ginger": "Cyberpunk 2077",
        "Bonus": "Cyberpunk 2077 Bonus Content",
        "Other": "Cyberpunk 2077 Fan Remake",
    }
    epic.get_library.return_value = [
        _item("Ginger", "cp"),
        _item("Bonus", "cp"),
        _item("Other", "elsewhere"),
    ]
    epic.get_catalog_item.side_effect = lambda tokens, item: _game(
        titles[item.app_name]
    )

    result = await sync_epic_library(epic_user)

    assert (result.created, result.skipped) == (2, 1)
    names = {db_rom_handler.get_rom(rom_id).name for rom_id in result.new_rom_ids}
    assert names == {"Cyberpunk 2077", "Cyberpunk 2077 Fan Remake"}


async def test_bonus_content_is_skipped_once_its_game_is_known(
    epic: MagicMock, epic_user: User, win: Platform
):
    epic.get_library.return_value = [_item("Ginger", "cp")]
    epic.get_catalog_item.return_value = _game("Cyberpunk 2077")
    await sync_epic_library(epic_user)
    epic.get_library.return_value = [_item("Ginger", "cp"), _item("Bonus", "cp")]
    epic.get_catalog_item.return_value = _game("Cyberpunk 2077 Bonus Content")

    result = await sync_epic_library(epic_user)

    assert (result.created, result.skipped) == (0, 1)


async def test_sync_puts_a_game_owned_on_steam_too_on_its_rom(
    epic: MagicMock, epic_user: User, win: Platform
):
    steam_rom = make_rom(win, "Control (steam-870780)", name="Control™")
    epic.get_library.return_value = [_item("Fern")]
    epic.get_catalog_item.return_value = _game("Control")

    result = await sync_epic_library(epic_user)

    assert (result.created, result.linked) == (0, 1)
    app_id = text_app_id("cat-Fern")
    assert db_storefront_library_handler.get_rom_ids_by_app_id(EPIC, [app_id]) == {
        app_id: steam_rom.id
    }


async def test_a_second_sync_keeps_known_games_without_asking_the_catalog(
    epic: MagicMock, epic_user: User, win: Platform
):
    epic.get_library.return_value = [_item("Fern")]
    epic.get_catalog_item.return_value = _game("Control")
    await sync_epic_library(epic_user)
    epic.get_catalog_item.reset_mock()

    result = await sync_epic_library(epic_user)

    epic.get_catalog_item.assert_not_awaited()
    assert (result.owned, result.linked, result.created) == (1, 1, 0)


async def test_sync_drops_games_no_longer_owned(
    epic: MagicMock, epic_user: User, win: Platform
):
    epic.get_library.return_value = [_item("Fern")]
    epic.get_catalog_item.return_value = _game("Control")
    await sync_epic_library(epic_user)
    epic.get_library.return_value = []

    result = await sync_epic_library(epic_user)

    assert result.removed == 1


async def test_an_expired_token_is_refreshed_and_stored(
    epic: MagicMock, admin_user: User, win: Platform
):
    epic.exchange_code.return_value = _tokens(expires_at=0)
    await link_epic_account(admin_user, PASTED)

    await sync_epic_library(admin_user)

    epic.refresh.assert_awaited_once()
    account = db_storefront_library_handler.get_account(admin_user.id, EPIC)
    assert account is not None
    assert unseal(account.sealed_tokens)["expires_at"] == 10**12


async def test_a_refused_refresh_asks_to_sign_in_again(
    epic: MagicMock, admin_user: User, win: Platform
):
    epic.exchange_code.return_value = _tokens(expires_at=0)
    await link_epic_account(admin_user, PASTED)
    epic.refresh.side_effect = EpicAuthError("Epic refused the sign-in")

    with pytest.raises(EpicLibraryError, match="Sign in to Epic again"):
        await sync_epic_library(admin_user)


async def test_unlinking_forgets_the_account_and_its_games(
    epic: MagicMock, epic_user: User, win: Platform
):
    epic.get_library.return_value = [_item("Fern")]
    epic.get_catalog_item.return_value = _game("Control")
    await sync_epic_library(epic_user)

    unlink_epic_account(epic_user)

    assert db_storefront_library_handler.get_account(epic_user.id, EPIC) is None
    assert not db_storefront_library_handler.get_owned_app_ids(epic_user.id, EPIC)


async def test_sync_without_an_account_fails(epic: MagicMock, admin_user: User):
    with pytest.raises(EpicLibraryError):
        await sync_epic_library(admin_user)
