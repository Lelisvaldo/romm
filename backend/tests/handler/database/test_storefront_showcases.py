"""The per-store showcase on the PC page: counts and covers no two stores share."""

import pytest
from tests.factories import STEAM_ID, make_platform, make_rom

from handler.database import (
    db_steam_library_handler,
    db_storefront_library_handler,
    db_user_handler,
)
from models.platform import Platform
from models.rom import Rom
from models.steam_library import SteamLibraryEntry
from models.storefront_account import StorefrontLibraryEntry
from models.user import User


@pytest.fixture
def win() -> Platform:
    return make_platform("win")


def _cover(win: Platform, name: str, **overrides) -> Rom:
    return make_rom(
        win, name, path_cover_s=f"roms/{win.id}/{name}/small.png", **overrides
    )


def _own_on_steam(user: User, roms: list[Rom]) -> None:
    db_user_handler.update_user(user.id, {"steam_id": STEAM_ID})
    db_steam_library_handler.replace_entries(
        user.id,
        STEAM_ID,
        [
            SteamLibraryEntry(
                rom_id=rom.id, steam_app_id=rom.steam_id, playtime_minutes=i
            )
            for i, rom in enumerate(roms)
        ],
    )


def _own_on(user: User, storefront: str, roms: list[Rom]) -> None:
    db_storefront_library_handler.replace_entries(
        user.id,
        storefront,
        [
            StorefrontLibraryEntry(
                user_id=user.id, rom_id=rom.id, storefront=storefront, app_id=rom.id
            )
            for rom in roms
        ],
    )


def test_counts_each_store_and_orders_by_size(win: Platform, admin_user: User):
    steam = [_cover(win, f"Steam {i}", steam_id=100 + i) for i in range(3)]
    gog = [_cover(win, "GOG 1")]
    _own_on_steam(admin_user, steam)
    _own_on(admin_user, "gog", gog)

    showcases = db_storefront_library_handler.get_showcases(admin_user.id, 12, "VR")

    assert [(s.storefront, s.rom_count) for s in showcases] == [
        ("steam", 3),
        ("gog", 1),
    ]


def test_a_rom_on_two_stores_lends_its_cover_to_the_smaller(
    win: Platform, admin_user: User
):
    shared = _cover(win, "Shared", steam_id=300)
    steam_only = _cover(win, "Steam only", steam_id=301)
    _own_on_steam(admin_user, [shared, steam_only])
    _own_on(admin_user, "epic", [shared])

    covers = {
        s.storefront: s.covers
        for s in db_storefront_library_handler.get_showcases(admin_user.id, 12, "VR")
    }

    assert covers["epic"] == [shared.path_cover_small]
    assert covers["steam"] == [steam_only.path_cover_small]


def test_most_played_first_and_capped(win: Platform, admin_user: User):
    roms = [_cover(win, f"Game {i}", steam_id=400 + i) for i in range(4)]
    _own_on_steam(admin_user, roms)

    (steam,) = db_storefront_library_handler.get_showcases(admin_user.id, 2, "VR")

    assert steam.rom_count == 4
    assert steam.covers == [roms[3].path_cover_small, roms[2].path_cover_small]


def test_roms_without_a_cover_count_but_show_nothing(win: Platform, admin_user: User):
    bare = make_rom(win, "No cover")
    _own_on(admin_user, "ea", [bare])

    (ea,) = db_storefront_library_handler.get_showcases(admin_user.id, 12, "VR")

    assert (ea.rom_count, ea.covers) == (1, [])


def test_vr_games_get_their_own_entry_and_covers(win: Platform, admin_user: User):
    vr = _cover(win, "Half-Life: Alyx", steam_id=546560, tags=["VR"])
    flat = _cover(win, "Portal", steam_id=400)
    _own_on_steam(admin_user, [vr, flat])

    showcases = {
        s.storefront: s
        for s in db_storefront_library_handler.get_showcases(admin_user.id, 12, "VR")
    }

    assert showcases["steam"].rom_count == 2
    assert showcases["steam"].covers == [flat.path_cover_small]
    assert (showcases["vr"].rom_count, showcases["vr"].covers) == (
        1,
        [vr.path_cover_small],
    )
