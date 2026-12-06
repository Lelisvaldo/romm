from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from tests.factories import make_platform, make_rom

from adapters.services.gog import GogAuthError, GogGameStats, GogRelease, GogUser
from endpoints.responses.rom import storefront_copies
from handler.database import db_rom_handler, db_storefront_library_handler
from handler.gog_library_handler import (
    GOG,
    GogLibraryError,
    link_gog_account,
    sync_gog_library,
    unlink_gog_account,
)
from handler.store_library import game_name_key
from models.platform import Platform
from models.rom import RomStorefront
from models.user import User
from utils.secret_box import unseal

PASTED = "https://embed.gog.com/on_login_success?origin=client&code=the-code"


def _tokens(expires_at: float = 10**12) -> dict[str, object]:
    return {
        "access_token": "access",
        "refresh_token": "refresh",
        "user_id": "48771",
        "expires_at": expires_at,
    }


def _release(product_id: int, title: str, release_type: str = "game") -> GogRelease:
    return GogRelease(
        product_id=product_id,
        title=title,
        release_type=release_type,
        visible_in_library=True,
        cover_url=f"https://images.gog.com/{product_id}.jpg",
        slug=title.lower().replace(" ", "_"),
        summary="",
        genres=[],
    )


@pytest.fixture
def win() -> Platform:
    return make_platform("win")


@pytest.fixture
def gog():
    service = MagicMock()
    service.exchange_code = AsyncMock(return_value=_tokens())
    service.refresh = AsyncMock(return_value=_tokens())
    service.get_user = AsyncMock(return_value=GogUser("48771", "lelis"))
    service.get_owned_ids = AsyncMock(return_value=[])
    service.get_stats = AsyncMock(return_value={})
    service.get_release = AsyncMock(return_value=None)
    with patch("handler.gog_library_handler.GogService", return_value=service):
        yield service


@pytest.fixture
async def gog_user(gog: MagicMock, admin_user: User) -> User:
    await link_gog_account(admin_user, PASTED)
    return admin_user


def test_name_keys_ignore_marks_case_and_punctuation():
    assert game_name_key("BioShock™ Infinite") == game_name_key("Bioshock: Infinite")
    assert game_name_key("Café") == "cafe"


async def test_linking_seals_the_tokens(gog: MagicMock, admin_user: User):
    account = await link_gog_account(admin_user, PASTED)

    gog.exchange_code.assert_awaited_once()
    assert gog.exchange_code.await_args.args[0] == "the-code"
    assert (account.account_id, account.username) == ("48771", "lelis")
    assert "refresh" not in account.sealed_tokens
    assert unseal(account.sealed_tokens)["refresh_token"] == "refresh"


async def test_a_refused_code_is_a_library_error(gog: MagicMock, admin_user: User):
    gog.exchange_code.side_effect = GogAuthError("GOG refused the sign-in")

    with pytest.raises(GogLibraryError):
        await link_gog_account(admin_user, PASTED)


async def test_a_paste_without_a_code_is_refused(gog: MagicMock, admin_user: User):
    with pytest.raises(GogLibraryError):
        await link_gog_account(admin_user, "https://www.gog.com/")


async def test_sync_adds_store_only_games_and_skips_the_rest(
    gog: MagicMock, gog_user: User, win: Platform
):
    gog.get_owned_ids.return_value = [1, 2, 3]
    gog.get_release.side_effect = lambda product_id: {
        1: _release(1, "The Witcher"),
        2: _release(2, "The Witcher Soundtrack", "dlc"),
    }.get(product_id)
    gog.get_stats.return_value = {1: GogGameStats(120, None)}

    result = await sync_gog_library(gog_user)

    assert (result.owned, result.created, result.skipped) == (3, 1, 2)
    [rom_id] = result.new_rom_ids
    rom = db_rom_handler.get_rom(rom_id)
    assert rom is not None
    assert rom.storefront == RomStorefront.GOG
    assert rom.name == "The Witcher"
    assert rom.url_cover == "https://images.gog.com/1.jpg"
    [copy] = storefront_copies(rom, gog_user.id)
    assert (copy.storefront, copy.app_id, copy.playtime_minutes) == ("gog", 1, 120)
    assert copy.launch_url == "goggalaxy://openGameView/1"
    assert copy.store_url == "https://www.gog.com/game/the_witcher"


async def test_sync_puts_a_game_owned_on_steam_too_on_its_rom(
    gog: MagicMock, gog_user: User, win: Platform
):
    steam_rom = make_rom(
        win, "BioShock Infinite (steam-8870)", name="BioShock™ Infinite"
    )
    gog.get_owned_ids.return_value = [5]
    gog.get_release.return_value = _release(5, "BioShock Infinite")

    result = await sync_gog_library(gog_user)

    assert (result.created, result.linked) == (0, 1)
    assert db_storefront_library_handler.get_rom_ids_by_app_id(GOG, [5]) == {
        5: steam_rom.id
    }


async def test_a_second_sync_keeps_known_games_without_asking_the_catalog(
    gog: MagicMock, gog_user: User, win: Platform
):
    gog.get_owned_ids.return_value = [1]
    gog.get_release.return_value = _release(1, "The Witcher")
    await sync_gog_library(gog_user)
    gog.get_release.reset_mock()

    result = await sync_gog_library(gog_user)

    gog.get_release.assert_not_awaited()
    assert (result.linked, result.created) == (1, 0)
    [entry] = db_storefront_library_handler.get_entries_for_roms(
        gog_user.id,
        db_storefront_library_handler.get_rom_ids_by_app_id(GOG, [1]).values(),
    ).popitem()[1]
    assert entry.slug == "the_witcher"


async def test_sync_drops_games_no_longer_owned(
    gog: MagicMock, gog_user: User, win: Platform
):
    gog.get_owned_ids.return_value = [1]
    gog.get_release.return_value = _release(1, "The Witcher")
    await sync_gog_library(gog_user)
    gog.get_owned_ids.return_value = []

    result = await sync_gog_library(gog_user)

    assert result.removed == 1
    assert db_storefront_library_handler.get_owned_app_ids(gog_user.id, GOG) == []


async def test_an_expired_token_is_refreshed_and_stored(
    gog: MagicMock, admin_user: User, win: Platform
):
    gog.exchange_code.return_value = _tokens(expires_at=0)
    await link_gog_account(admin_user, PASTED)
    gog.refresh.return_value = {**_tokens(), "access_token": "new"}

    await sync_gog_library(admin_user)

    gog.refresh.assert_awaited_once()
    account = db_storefront_library_handler.get_account(admin_user.id, GOG)
    assert account is not None
    assert unseal(account.sealed_tokens)["access_token"] == "new"


async def test_a_refused_refresh_asks_to_sign_in_again(
    gog: MagicMock, admin_user: User, win: Platform
):
    gog.exchange_code.return_value = _tokens(expires_at=0)
    await link_gog_account(admin_user, PASTED)
    gog.refresh.side_effect = GogAuthError("GOG refused the sign-in")

    with pytest.raises(GogLibraryError, match="Sign in to GOG again"):
        await sync_gog_library(admin_user)


async def test_unlinking_forgets_the_account_and_its_games(
    gog: MagicMock, gog_user: User, win: Platform
):
    gog.get_owned_ids.return_value = [1]
    gog.get_release.return_value = _release(1, "The Witcher")
    await sync_gog_library(gog_user)

    unlink_gog_account(gog_user)

    assert db_storefront_library_handler.get_account(gog_user.id, GOG) is None
    assert db_storefront_library_handler.get_owned_app_ids(gog_user.id, GOG) == []


async def test_sync_without_an_account_fails(gog: MagicMock, admin_user: User):
    with pytest.raises(GogLibraryError):
        await sync_gog_library(admin_user)
