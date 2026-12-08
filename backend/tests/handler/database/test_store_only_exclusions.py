"""Store-only roms honour the config's excluded folder names."""

from unittest.mock import patch

import pytest
from tests.factories import make_platform

from config.config_manager import config_manager as cm
from handler.database import db_steam_library_handler, db_storefront_library_handler
from handler.store_library import store_only_rom
from models.platform import Platform
from models.rom import RomStorefront


@pytest.fixture
def win() -> Platform:
    return make_platform("win")


@pytest.fixture(autouse=True)
def excluded_names():
    config = cm.get_config()
    with (
        patch.object(
            config,
            "EXCLUDED_MULTI_FILES",
            ["Microsoft Mahjong (xbox-1)", "*demo*"],
        ),
        patch.object(cm, "get_config", return_value=config),
    ):
        yield


def test_storefront_sync_skips_excluded_names(win: Platform):
    roms = {
        app_id: store_only_rom(
            win,
            RomStorefront.XBOX,
            title=title,
            store_tag=f"xbox-{app_id}",
            cover_url="",
        )
        for app_id, title in [
            (1, "Microsoft Mahjong"),
            (2, "Forza Motorsport 7 Demo"),
            (3, "Halo Infinite"),
        ]
    }

    rom_ids = db_storefront_library_handler.add_store_only_roms(roms)

    assert list(rom_ids) == [3]


def test_steam_sync_skips_excluded_names(win: Platform):
    roms = []
    for app_id, title in [(10, "Some Demo"), (20, "Portal")]:
        rom = store_only_rom(
            win,
            RomStorefront.STEAM,
            title=title,
            store_tag=f"steam-{app_id}",
            cover_url="",
        )
        rom.steam_id = app_id
        roms.append(rom)

    result = db_steam_library_handler.add_store_only_roms(roms)

    assert list(result.rom_ids) == [20]
