"""SteamGridDB looks a game up by its Steam app id before searching by title."""

from unittest.mock import AsyncMock, patch

from tests.handler.scan_stubs import add_n64_platform, add_rom, run_scan

from handler.metadata.libretro_handler import LibretroRom
from handler.metadata.sgdb_handler import SGDBRom
from handler.scan.sources import MetadataSource, ScanType

FS_NAME = "Battlefield 3 (steam-1238820)"


def _identified_by_libretro():
    # SteamGridDB only runs once another source has identified the rom.
    return patch(
        "handler.scan.lookups.meta_libretro_handler.get_rom",
        new=AsyncMock(
            return_value=LibretroRom(libretro_id="bf3", name="Battlefield 3")
        ),
    )


async def test_a_steam_app_id_skips_the_title_search():
    platform = add_n64_platform()
    rom = add_rom(platform, FS_NAME, "Battlefield 3", steam_id=1238820)

    with (
        _identified_by_libretro(),
        patch(
            "handler.scan.lookups.meta_sgdb_handler.get_rom_by_steam_id",
            new=AsyncMock(
                return_value=SGDBRom(sgdb_id=9, url_cover="https://g/bf3.png")
            ),
        ) as by_steam_id,
        patch(
            "handler.scan.lookups.meta_sgdb_handler.get_details_by_names",
            new=AsyncMock(return_value=SGDBRom(sgdb_id=None)),
        ) as by_names,
    ):
        result = await run_scan(
            platform,
            rom,
            scan_type=ScanType.COMPLETE,
            metadata_sources=[MetadataSource.LIBRETRO, MetadataSource.SGDB],
        )

    by_steam_id.assert_awaited_once_with(1238820)
    by_names.assert_not_awaited()
    assert result.sgdb_id == 9


async def test_an_unknown_steam_app_id_falls_back_to_the_title():
    platform = add_n64_platform()
    rom = add_rom(platform, FS_NAME, "Battlefield 3", steam_id=1238820)

    with (
        _identified_by_libretro(),
        patch(
            "handler.scan.lookups.meta_sgdb_handler.get_rom_by_steam_id",
            new=AsyncMock(return_value=SGDBRom(sgdb_id=None)),
        ),
        patch(
            "handler.scan.lookups.meta_sgdb_handler.get_details_by_names",
            new=AsyncMock(return_value=SGDBRom(sgdb_id=None)),
        ) as by_names,
    ):
        await run_scan(
            platform,
            rom,
            scan_type=ScanType.COMPLETE,
            metadata_sources=[MetadataSource.LIBRETRO, MetadataSource.SGDB],
        )

    by_names.assert_awaited_once()
