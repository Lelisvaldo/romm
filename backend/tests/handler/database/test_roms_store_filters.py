"""The `owned_on_*` and `store_played` filters over each user's store copies."""

from typing import Any

import pytest
from tests.factories import make_platform, make_rom, make_steam_library_entry

from handler.database import db_rom_handler, db_storefront_library_handler
from models.platform import Platform
from models.rom import Rom
from models.storefront_account import StorefrontLibraryEntry
from models.user import User


@pytest.fixture
def win() -> Platform:
    return make_platform("win")


def _rom_ids(user: User, **filters: Any) -> set[int]:
    return {
        rom.id for rom in db_rom_handler.get_roms_scalar(user_id=user.id, **filters)
    }


def _own_on_gog(user: User, *games: tuple[Rom, int], store: str = "gog") -> None:
    db_storefront_library_handler.replace_entries(
        user.id,
        store,
        [
            StorefrontLibraryEntry(rom_id=rom.id, app_id=rom.id, playtime_minutes=time)
            for rom, time in games
        ],
    )


def test_matches_the_users_gog_games(
    win: Platform, admin_user: User, editor_user: User
):
    owned = make_rom(win, "SWAT 4")
    other = make_rom(win, "Portal")
    _own_on_gog(admin_user, (owned, 0))

    assert _rom_ids(admin_user, owned_on_gog=True) == {owned.id}
    assert other.id in _rom_ids(admin_user, owned_on_gog=False)
    assert _rom_ids(editor_user, owned_on_gog=True) == set()


def test_epic_and_gog_filters_keep_apart(win: Platform, admin_user: User):
    on_epic = make_rom(win, "Control")
    on_gog = make_rom(win, "SWAT 4")
    _own_on_gog(admin_user, (on_epic, 0), store="epic")
    _own_on_gog(admin_user, (on_gog, 0))

    assert _rom_ids(admin_user, owned_on_epic=True) == {on_epic.id}
    assert _rom_ids(admin_user, owned_on_gog=True) == {on_gog.id}
    assert _rom_ids(admin_user, owned_on_xbox=True) == set()
    assert _rom_ids(admin_user, owned_on_battlenet=True) == set()


def test_store_played_reads_every_store(win: Platform, admin_user: User):
    steam_played = make_rom(win, "Half-Life 2", steam_id=220)
    gog_played = make_rom(win, "SWAT 4")
    never = make_rom(win, "Thief")
    make_steam_library_entry(admin_user, steam_played, playtime_minutes=5)
    _own_on_gog(admin_user, (gog_played, 32), (never, 0))

    assert _rom_ids(admin_user, store_played=True) == {
        steam_played.id,
        gog_played.id,
    }
    assert never.id in _rom_ids(admin_user, store_played=False)
