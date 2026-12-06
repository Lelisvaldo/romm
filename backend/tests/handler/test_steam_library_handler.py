import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from rq.exceptions import DuplicateJobError
from sqlalchemy import event
from tests.factories import STEAM_ID, make_platform, make_rom, steam_player_summary

from adapters.services.steam import SteamAppLookup, SteamWebAPIError
from adapters.services.steam_types import SteamOwnedGame, SteamPlayerAchievement
from endpoints.responses.identity import UserSchema
from endpoints.responses.rom import storefront_copies, storefront_dlcs
from handler.database import (
    db_collection_handler,
    db_platform_handler,
    db_rom_handler,
    db_steam_library_handler,
    db_storefront_apps_handler,
    db_storefront_library_handler,
    db_user_handler,
)
from handler.database.base_handler import sync_engine
from handler.metadata import meta_igdb_handler
from handler.steam_library_handler import (
    STEAM,
    STEAM_FS_SUBDIR,
    SteamLibraryError,
    SteamUserGameProgression,
    is_steam_game_completed,
    link_steam_profile,
    queue_steam_achievements_sync,
    resolve_steam_account,
    steam_library_platform,
    steam_web_api,
    sync_steam_achievements,
    sync_steam_library,
    unlink_steam_profile,
)
from handler.storefront_rules import AppOverride, StorefrontRules
from models.collection import SmartCollection
from models.platform import Platform
from models.rom import RomStorefront, RomUserStatus
from models.storefront_app import StorefrontAppStatus, StorefrontAppVR
from models.user import User


@pytest.fixture
def steam_api():
    api = MagicMock()
    api.get_player_summary = AsyncMock(
        return_value={"steamid": STEAM_ID, "personaname": "Gabe"}
    )
    api.get_owned_games = AsyncMock(return_value=[])
    api.get_player_achievements = AsyncMock(return_value=[])
    with patch("handler.steam_library_handler.steam_web_api", return_value=api):
        yield api


@pytest.fixture(autouse=True)
def store():
    """The storefront, which by default doesn't answer, leaving every app a game."""
    service = MagicMock()
    service.lookup_app = AsyncMock(return_value=None)
    with patch("handler.steam_library_handler.SteamService", return_value=service):
        yield service


@pytest.fixture(autouse=True)
def rules():
    rules = StorefrontRules(tag_vr="VR", tag_vr_only="Só VR")
    with patch(
        "handler.steam_library_handler.load_storefront_rules", return_value=rules
    ):
        yield rules


@pytest.fixture(autouse=True)
def queue_achievements():
    with patch("handler.steam_library_handler.queue_steam_achievements_sync") as queue:
        yield queue


async def test_describes_the_signed_in_account(steam_api: MagicMock):
    summary = await resolve_steam_account(STEAM_ID)

    assert summary["steamid"] == STEAM_ID
    steam_api.get_player_summary.assert_awaited_once_with(STEAM_ID)


@pytest.mark.parametrize("steam_id", ["", "gabe", "123", f"{STEAM_ID}0"])
async def test_only_a_steamid64_is_accepted(steam_id: str, steam_api: MagicMock):
    with pytest.raises(SteamLibraryError, match="isn't a SteamID64"):
        await resolve_steam_account(steam_id)

    steam_api.get_player_summary.assert_not_awaited()


async def test_an_unknown_id_is_an_error(steam_api: MagicMock):
    steam_api.get_player_summary.return_value = None

    with pytest.raises(SteamLibraryError, match=STEAM_ID):
        await resolve_steam_account(STEAM_ID)


async def test_a_steam_failure_is_reported_as_a_library_error(steam_api: MagicMock):
    steam_api.get_player_summary.side_effect = SteamWebAPIError("Steam rejected it")

    with pytest.raises(SteamLibraryError, match="Steam rejected it"):
        await resolve_steam_account(STEAM_ID)


@patch("handler.steam_library_handler.STEAM_API_KEY", None)
def test_needs_an_api_key():
    with pytest.raises(SteamLibraryError, match="STEAM_API_KEY"):
        steam_web_api()


@pytest.fixture
def steam_user(admin_user: User) -> User:
    db_user_handler.update_user(admin_user.id, {"steam_id": STEAM_ID})
    user = db_user_handler.get_user(admin_user.id)
    assert user is not None
    return user


@pytest.fixture
def win() -> Platform:
    return make_platform("win")


def _game(
    app_id: int, name: str, playtime: int = 0, last_played: int = 0
) -> SteamOwnedGame:
    return {
        "appid": app_id,
        "name": name,
        "playtime_forever": playtime,
        "rtime_last_played": last_played,
    }


async def test_creates_store_only_roms_for_games_not_in_the_library(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [
        _game(220, "Half-Life 2", playtime=90, last_played=1_700_000_000)
    ]

    result = await sync_steam_library(steam_user)

    assert (result.owned, result.linked, result.created, result.removed) == (1, 0, 1, 0)
    [entry] = db_steam_library_handler.get_entries(steam_user.id)
    rom = db_rom_handler.get_rom(entry.rom_id)
    assert rom is not None
    assert rom.platform_id == win.id
    assert rom.name == "Half-Life 2"
    assert rom.steam_id == 220
    assert rom.storefront == RomStorefront.STEAM
    assert rom.fs_name == "Half-Life 2 (steam-220)"
    assert rom.fs_path.endswith(f"/{STEAM_FS_SUBDIR}")
    assert not rom.has_file_on_disk
    assert entry.playtime_minutes == 90
    assert entry.last_played_at is not None
    assert entry.last_played_at.replace(tzinfo=None) == datetime.fromtimestamp(
        1_700_000_000, timezone.utc
    ).replace(tzinfo=None)
    assert result.unmatched_rom_ids == [rom.id]


async def test_links_a_rom_already_in_the_library(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    owned_copy = make_rom(win, "Portal", steam_id=400)
    steam_api.get_owned_games.return_value = [_game(400, "Portal")]

    result = await sync_steam_library(steam_user)

    assert (result.linked, result.created) == (1, 0)
    [entry] = db_steam_library_handler.get_entries(steam_user.id)
    assert entry.rom_id == owned_copy.id
    assert entry.last_played_at is None
    assert result.unmatched_rom_ids == []


async def test_prefers_a_rom_with_a_file_over_a_store_only_one(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    make_rom(
        win,
        "Portal 2",
        fs_stem="Portal 2 (steam-620)",
        steam_id=620,
        storefront="steam",
    )
    with_file = make_rom(make_platform("linux"), "Portal 2", steam_id=620)
    steam_api.get_owned_games.return_value = [_game(620, "Portal 2")]

    await sync_steam_library(steam_user)

    [entry] = db_steam_library_handler.get_entries(steam_user.id)
    assert entry.rom_id == with_file.id


@pytest.mark.parametrize(
    ("kind", "overrides"),
    [
        ("physical", {"is_physical": True}),
        ("missing", {"missing_from_fs": True}),
    ],
)
async def test_prefers_a_rom_with_a_file_over_one_without(
    kind: str,
    overrides: dict[str, Any],
    steam_api: MagicMock,
    steam_user: User,
    win: Platform,
):
    """A copy with no readable file loses even when it was created first."""
    make_rom(make_platform("linux"), "Portal 2", steam_id=620, **overrides)
    with_file = make_rom(make_platform("mac"), "Portal 2", steam_id=620)
    steam_api.get_owned_games.return_value = [_game(620, "Portal 2")]

    await sync_steam_library(steam_user)

    [entry] = db_steam_library_handler.get_entries(steam_user.id)
    assert entry.rom_id == with_file.id


async def test_imported_games_reach_collections_that_do_not_filter_on_steam(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    """A store-only rom is a library row, so it cannot wait on the metadata scan."""
    collection = db_collection_handler.add_smart_collection(
        SmartCollection(
            name="Windows games",
            description="",
            user_id=steam_user.id,
            filter_criteria={"platform_ids": [win.id]},
        )
    )
    db_collection_handler.refresh_smart_collections()
    seeded = db_collection_handler.get_smart_collection(collection.id)
    assert seeded is not None and seeded.rom_count == 0
    steam_api.get_owned_games.return_value = [_game(220, "Half-Life 2")]

    await sync_steam_library(steam_user)

    after = db_collection_handler.get_smart_collection(collection.id)
    assert after is not None and after.rom_count == 1


async def test_a_second_sync_reuses_the_store_only_rom(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [_game(220, "Half-Life 2")]
    await sync_steam_library(steam_user)

    result = await sync_steam_library(steam_user)

    assert (result.linked, result.created) == (1, 0)
    assert len(db_steam_library_handler.get_entries(steam_user.id)) == 1


async def test_a_sync_records_when_it_read_the_library(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [_game(220, "Half-Life 2")]

    await sync_steam_library(steam_user)

    account = db_storefront_library_handler.get_account(steam_user.id, STEAM)
    assert account is not None and account.last_synced_at is not None
    assert account.account_id == steam_user.steam_id

    unlink_steam_profile(_reload(steam_user))

    assert db_storefront_library_handler.get_account(steam_user.id, STEAM) is None


async def test_a_store_only_rom_that_lost_its_steam_id_is_relinked(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [_game(220, "Half-Life 2")]
    await sync_steam_library(steam_user)
    [entry] = db_steam_library_handler.get_entries(steam_user.id)
    db_rom_handler.update_rom(entry.rom_id, {"steam_id": None})

    result = await sync_steam_library(steam_user)

    assert result.created == 0
    [relinked] = db_steam_library_handler.get_entries(steam_user.id)
    assert relinked.rom_id == entry.rom_id
    rom = db_rom_handler.get_rom(entry.rom_id)
    assert rom is not None and rom.steam_id == 220


async def test_forgets_games_no_longer_owned(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [
        _game(220, "Half-Life 2"),
        _game(400, "Portal"),
    ]
    await sync_steam_library(steam_user)
    steam_api.get_owned_games.return_value = [_game(400, "Portal", playtime=30)]

    result = await sync_steam_library(steam_user)

    assert result.removed == 1
    [entry] = db_steam_library_handler.get_entries(steam_user.id)
    assert (entry.steam_app_id, entry.playtime_minutes) == (400, 30)


async def test_an_unchanged_library_writes_no_entry(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [
        _game(220, "Half-Life 2", playtime=90, last_played=1_700_000_000)
    ]
    await sync_steam_library(steam_user)
    statements: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        statements.append(statement)

    event.listen(sync_engine, "before_cursor_execute", record)
    try:
        await sync_steam_library(steam_user)
    finally:
        event.remove(sync_engine, "before_cursor_execute", record)

    assert not [s for s in statements if s.startswith("UPDATE steam_library_entries")]


async def test_a_matched_store_only_rom_is_not_scanned_again(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [_game(220, "Half-Life 2")]
    [rom_id] = (await sync_steam_library(steam_user)).unmatched_rom_ids
    db_rom_handler.update_rom(rom_id, {"url_cover": "https://example.com/cover.jpg"})

    result = await sync_steam_library(steam_user)

    assert result.unmatched_rom_ids == []


async def test_a_sync_moves_an_owned_on_steam_smart_collection(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    rom = make_rom(win, "Portal", steam_id=400)
    smart_collection = db_collection_handler.add_smart_collection(
        SmartCollection(
            name="Owned on Steam",
            description="",
            user_id=steam_user.id,
            filter_criteria={"owned_on_steam": True},
        )
    )
    steam_api.get_owned_games.return_value = [_game(400, "Portal")]

    await sync_steam_library(steam_user)

    after = db_collection_handler.get_smart_collection(smart_collection.id)
    assert after is not None and after.rom_ids == [rom.id]


async def test_a_sync_checks_only_the_owners_owned_on_steam_collections(
    steam_api: MagicMock, steam_user: User, editor_user: User, win: Platform
):
    rom = make_rom(win, "Portal", steam_id=400)
    owners, _, _ = (
        db_collection_handler.add_smart_collection(
            SmartCollection(
                name=name, description="", user_id=user.id, filter_criteria=criteria
            )
        )
        for name, user, criteria in (
            ("Owned", steam_user, {"owned_on_steam": True}),
            ("Theirs", editor_user, {"owned_on_steam": True}),
            ("Portal", steam_user, {"search_term": "Portal"}),
        )
    )
    steam_api.get_owned_games.return_value = [_game(400, "Portal")]

    with patch.object(
        db_rom_handler,
        "get_smart_collection_matches",
        wraps=db_rom_handler.get_smart_collection_matches,
    ) as matches:
        await sync_steam_library(steam_user)

    checked = {call.kwargs["smart_collection"].id for call in matches.call_args_list}
    assert checked == {owners.id}
    after = db_collection_handler.get_smart_collection(owners.id)
    assert after is not None and after.rom_ids == [rom.id]


async def test_an_account_unlinked_mid_sync_keeps_its_games_forgotten(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    async def unlink_while_fetching(steam_id: str) -> list[SteamOwnedGame]:
        unlink_steam_profile(steam_user)
        return [_game(220, "Half-Life 2")]

    steam_api.get_owned_games.side_effect = unlink_while_fetching

    with pytest.raises(SteamLibraryError, match="changed during the sync"):
        await sync_steam_library(steam_user)
    assert db_steam_library_handler.get_entries(steam_user.id) == []


async def test_a_private_library_is_an_error(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = None

    with pytest.raises(SteamLibraryError, match="Game details"):
        await sync_steam_library(steam_user)


async def test_an_unlinked_user_is_an_error(admin_user: User):
    with pytest.raises(SteamLibraryError, match="no linked Steam account"):
        await sync_steam_library(admin_user)


async def test_uses_the_existing_win_platform(win: Platform):
    platform = await steam_library_platform()

    assert platform.id == win.id


async def test_creates_the_win_platform_and_its_folder():
    with (
        patch(
            "handler.steam_library_handler.fs_platform_handler.add_platform",
            new_callable=AsyncMock,
        ) as add_folder,
        patch.object(
            meta_igdb_handler,
            "get_platform_discovery",
            new_callable=AsyncMock,
            return_value={},
        ),
    ):
        platform = await steam_library_platform()

    add_folder.assert_awaited_once_with(fs_slug="win")
    assert (platform.slug, platform.fs_slug) == ("win", "win")
    assert db_platform_handler.get_platform_by_slug("win") is not None


async def test_concurrent_first_syncs_create_one_win_platform():
    async def slow_discovery(*_args: object, **_kwargs: object) -> dict[str, Any]:
        await asyncio.sleep(0.05)
        return {}

    with (
        patch(
            "handler.steam_library_handler.fs_platform_handler.add_platform",
            new_callable=AsyncMock,
        ),
        patch.object(
            meta_igdb_handler, "get_platform_discovery", side_effect=slow_discovery
        ),
    ):
        first, second = await asyncio.gather(
            steam_library_platform(), steam_library_platform()
        )

    assert first.id == second.id
    assert [p.id for p in db_platform_handler.get_platforms() if p.slug == "win"] == [
        first.id
    ]


async def test_a_folder_that_cannot_be_created_is_an_error():
    with patch(
        "handler.steam_library_handler.fs_platform_handler.add_platform",
        new_callable=AsyncMock,
        side_effect=PermissionError("read-only"),
    ):
        with pytest.raises(SteamLibraryError, match="platform folder"):
            await steam_library_platform()


def _unlocks(*states: bool) -> list[SteamPlayerAchievement]:
    return [
        {"apiname": f"ACH_{i}", "achieved": int(done), "unlocktime": 1_700_000_000 + i}
        for i, done in enumerate(states)
    ]


HALF_LIFE_2_PLAYED = _game(220, "Half-Life 2", playtime=90, last_played=1_700_000_000)


def _reload(user: User) -> User:
    stored = db_user_handler.get_user(user.id)
    assert stored is not None
    return stored


def _progression(user: User) -> dict[str, Any]:
    return _reload(user).steam_progression or {}


async def _sync_achievements(user: User) -> None:
    """The job the library sync queues, run in place."""
    await sync_steam_achievements(_reload(user))


async def test_a_library_sync_queues_the_achievements_job(
    steam_api: MagicMock, steam_user: User, win: Platform, queue_achievements
):
    await sync_steam_library(steam_user)

    queue_achievements.assert_called_once_with(steam_user.id)


def test_the_achievements_job_is_queued_once_per_user():
    with patch("handler.steam_library_handler.low_prio_queue") as queue:
        queue.enqueue.side_effect = [None, DuplicateJobError()]
        queue_steam_achievements_sync(7)
        queue_steam_achievements_sync(7)

    first = queue.enqueue.call_args_list[0]
    assert first.kwargs["job_id"] == "steam_achievements_sync_7"
    assert first.kwargs["unique"] is True


async def test_a_sync_stores_unlocks_and_completes_fully_unlocked_games(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    regional_copy = make_rom(win, "Half-Life 2 (EU)", steam_id=220)
    steam_api.get_owned_games.return_value = [
        HALF_LIFE_2_PLAYED,
        _game(400, "Portal", playtime=30, last_played=1_700_000_500),
    ]
    steam_api.get_player_achievements.side_effect = lambda _id, app_id: (
        _unlocks(True, True) if app_id == 220 else _unlocks(True, False)
    )
    await sync_steam_library(steam_user)

    await _sync_achievements(steam_user)

    results = {g["rom_steam_id"]: g for g in _progression(steam_user)["results"]}
    assert (results[220]["num_unlocked"], results[220]["num_achievements"]) == (2, 2)
    assert (results[400]["num_unlocked"], results[400]["num_achievements"]) == (1, 2)
    assert results[400]["earned_achievements"] == [
        {"api_name": "ACH_0", "unlock_time": 1_700_000_000}
    ]
    assert results[220]["rtime_last_played"] == 1_700_000_000
    completed = db_rom_handler.get_rom_user(regional_copy.id, steam_user.id)
    assert completed is not None and completed.status == RomUserStatus.COMPLETED_100
    portal_rom_id = next(
        e.rom_id
        for e in db_steam_library_handler.get_entries(steam_user.id)
        if e.steam_app_id == 400
    )
    started = db_rom_handler.get_rom_user(portal_rom_id, steam_user.id)
    assert started is None or started.status is None


async def test_a_game_not_played_since_the_last_sync_is_not_read_again(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [HALF_LIFE_2_PLAYED]
    steam_api.get_player_achievements.return_value = _unlocks(True)
    await sync_steam_library(steam_user)
    await _sync_achievements(steam_user)

    await _sync_achievements(steam_user)
    assert steam_api.get_player_achievements.await_count == 1

    steam_api.get_owned_games.return_value = [
        _game(220, "Half-Life 2", playtime=120, last_played=1_700_009_000)
    ]
    await sync_steam_library(_reload(steam_user))
    await _sync_achievements(steam_user)
    assert steam_api.get_player_achievements.await_count == 2


async def test_a_copy_matched_after_an_unchanged_sync_is_completed(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [HALF_LIFE_2_PLAYED]
    steam_api.get_player_achievements.return_value = _unlocks(True)
    await sync_steam_library(steam_user)
    await _sync_achievements(steam_user)
    later_copy = make_rom(win, "Half-Life 2 (EU)", steam_id=220)

    await _sync_achievements(steam_user)

    assert steam_api.get_player_achievements.await_count == 1
    completed = db_rom_handler.get_rom_user(later_copy.id, steam_user.id)
    assert completed is not None and completed.status == RomUserStatus.COMPLETED_100


async def test_a_game_never_played_is_not_read(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [_game(220, "Half-Life 2")]
    await sync_steam_library(steam_user)

    await _sync_achievements(steam_user)

    steam_api.get_player_achievements.assert_not_awaited()
    assert _progression(steam_user)["results"] == []


async def test_a_game_without_stats_is_kept_so_it_is_not_read_again(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [HALF_LIFE_2_PLAYED]
    await sync_steam_library(steam_user)

    await _sync_achievements(steam_user)

    [game] = _progression(steam_user)["results"]
    assert (game["num_achievements"], game["num_unlocked"]) == (0, 0)


async def test_a_failed_read_keeps_what_the_last_sync_stored(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [HALF_LIFE_2_PLAYED]
    steam_api.get_player_achievements.return_value = _unlocks(True, False)
    await sync_steam_library(steam_user)
    await _sync_achievements(steam_user)
    steam_api.get_owned_games.return_value = [
        _game(220, "Half-Life 2", playtime=95, last_played=1_700_000_900)
    ]
    steam_api.get_player_achievements.side_effect = SteamWebAPIError(
        "Steam answered with HTTP 500", status=500
    )
    await sync_steam_library(_reload(steam_user))

    await _sync_achievements(steam_user)

    [game] = _progression(steam_user)["results"]
    assert (game["num_unlocked"], game["playtime_forever"]) == (1, 90)


async def test_private_game_details_stop_the_reads(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [
        HALF_LIFE_2_PLAYED,
        _game(400, "Portal", playtime=30, last_played=1_700_000_500),
    ]
    steam_api.get_player_achievements.return_value = None
    await sync_steam_library(steam_user)

    await _sync_achievements(steam_user)

    assert steam_api.get_player_achievements.await_count == 1
    assert _progression(steam_user)["results"] == []


async def test_progression_read_for_an_unlinked_account_is_not_stored(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [HALF_LIFE_2_PLAYED]
    await sync_steam_library(steam_user)
    user = _reload(steam_user)

    async def unlink_while_reading(
        _steam_id: str, _app_id: int
    ) -> list[SteamPlayerAchievement]:
        unlink_steam_profile(user)
        return _unlocks(True)

    steam_api.get_player_achievements.side_effect = unlink_while_reading

    await sync_steam_achievements(user)

    assert _progression(user) == {}


async def test_games_past_the_read_budget_wait_for_the_next_sync(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [
        HALF_LIFE_2_PLAYED,
        _game(400, "Portal", playtime=30, last_played=1_700_000_500),
    ]
    steam_api.get_player_achievements.return_value = _unlocks(True)
    await sync_steam_library(steam_user)

    with patch("handler.steam_library_handler.STEAM_ACHIEVEMENT_READS_PER_SYNC", 1):
        await _sync_achievements(steam_user)
        assert len(_progression(steam_user)["results"]) == 1
        await _sync_achievements(steam_user)

    assert {g["rom_steam_id"] for g in _progression(steam_user)["results"]} == {
        220,
        400,
    }
    assert steam_api.get_player_achievements.await_count == 2


async def test_reads_stop_after_several_failures_in_a_row(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [
        _game(app_id, f"Game {app_id}", playtime=10, last_played=1_700_000_000)
        for app_id in range(1, 6)
    ]
    steam_api.get_player_achievements.side_effect = SteamWebAPIError(
        "Steam did not answer in time"
    )
    await sync_steam_library(steam_user)

    await _sync_achievements(steam_user)

    assert steam_api.get_player_achievements.await_count == 3


async def test_malformed_unlocks_are_coerced_or_dropped(
    steam_api: MagicMock, steam_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [HALF_LIFE_2_PLAYED]
    steam_api.get_player_achievements.return_value = cast(
        Any,
        [
            {"apiname": "GOOD", "achieved": 1, "unlocktime": "1700000000"},
            {"apiname": "BAD_TIME", "achieved": 1, "unlocktime": None},
            {"apiname": "TEXT_FLAG", "achieved": "0", "unlocktime": 1},
            {"apiname": 5, "achieved": 1, "unlocktime": 1},
            "not an object",
        ],
    )
    await sync_steam_library(steam_user)

    await _sync_achievements(steam_user)

    [game] = _progression(steam_user)["results"]
    assert (game["num_achievements"], game["num_unlocked"]) == (3, 2)
    assert game["earned_achievements"] == [
        {"api_name": "GOOD", "unlock_time": 1_700_000_000},
        {"api_name": "BAD_TIME", "unlock_time": 0},
    ]
    UserSchema.model_validate(_reload(steam_user))


def test_linking_another_account_or_unlinking_drops_the_progression(steam_user: User):
    stored = {"total": 1, "results": []}
    db_user_handler.update_user(steam_user.id, {"steam_progression": stored})

    link_steam_profile(steam_user, steam_player_summary(STEAM_ID))
    assert _progression(steam_user) == stored

    link_steam_profile(
        _reload(steam_user), steam_player_summary("76561197960265728", "Other")
    )
    assert _progression(steam_user) == {}

    db_user_handler.update_user(steam_user.id, {"steam_progression": stored})
    unlink_steam_profile(_reload(steam_user))
    assert _progression(steam_user) == {}


@pytest.mark.parametrize(
    ("total", "unlocked", "expected"),
    [(2, 2, True), (2, 1, False), (0, 0, False)],
)
def test_a_game_is_completed_only_with_every_achievement(
    total: int, unlocked: int, expected: bool
):
    game: SteamUserGameProgression = {
        "rom_steam_id": 220,
        "rtime_last_played": None,
        "playtime_forever": 1,
        "num_achievements": total,
        "num_unlocked": unlocked,
        "earned_achievements": [],
    }
    assert is_steam_game_completed(game) is expected


def _store_answers(store: MagicMock, apps: dict[int, dict[str, Any] | None]) -> None:
    """Make the store describe each app in `apps`, None meaning it's gone."""

    async def lookup(app_id: int) -> SteamAppLookup | None:
        if app_id not in apps:
            return SteamAppLookup(found=True, details=cast(Any, {"type": "game"}))
        details = apps[app_id]
        return SteamAppLookup(found=details is not None, details=cast(Any, details))

    store.lookup_app.side_effect = lookup


async def test_an_app_that_is_not_a_game_gets_no_rom_and_is_recorded(
    steam_api: MagicMock, steam_user: User, win: Platform, store: MagicMock
):
    _store_answers(store, {431960: {"type": "game", "genres": [{"id": "57"}]}})
    steam_api.get_owned_games.return_value = [
        _game(220, "Half-Life 2"),
        _game(431960, "Wallpaper Engine"),
        _game(42690, "Call of Duty: Modern Warfare 3 - Multiplayer"),
    ]

    result = await sync_steam_library(steam_user)

    assert (result.owned, result.created, result.ignored) == (3, 1, 2)
    [entry] = db_steam_library_handler.get_entries(steam_user.id)
    assert entry.steam_app_id == 220
    apps = db_storefront_apps_handler.get_apps("steam", [431960, 42690])
    assert (apps[431960].status, apps[431960].reason) == ("ignored", "utility")
    assert (apps[42690].status, apps[42690].reason) == ("ignored", "separate_part")


async def test_the_store_is_asked_about_an_app_once(
    steam_api: MagicMock, steam_user: User, win: Platform, store: MagicMock
):
    _store_answers(store, {})
    steam_api.get_owned_games.return_value = [_game(220, "Half-Life 2")]
    await sync_steam_library(steam_user)

    await sync_steam_library(steam_user)

    store.lookup_app.assert_awaited_once_with(220)


async def test_an_app_the_store_did_not_answer_for_is_asked_again(
    steam_api: MagicMock, steam_user: User, win: Platform, store: MagicMock
):
    steam_api.get_owned_games.return_value = [_game(220, "Half-Life 2")]
    result = await sync_steam_library(steam_user)
    assert result.created == 1

    await sync_steam_library(steam_user)

    assert store.lookup_app.await_count == 2


async def test_a_store_only_rom_of_an_app_now_ignored_is_deleted(
    steam_api: MagicMock, steam_user: User, win: Platform, store: MagicMock
):
    steam_api.get_owned_games.return_value = [_game(1, "Tool"), _game(220, "HL2")]
    await sync_steam_library(steam_user)
    [tool_entry] = [
        e
        for e in db_steam_library_handler.get_entries(steam_user.id)
        if e.steam_app_id == 1
    ]
    _store_answers(store, {1: {"type": "application"}})
    with patch(
        "handler.steam_library_handler.STOREFRONT_APP_RECHECK_AFTER", timedelta(0)
    ):
        result = await sync_steam_library(steam_user)

    assert result.ignored == 1
    assert db_rom_handler.get_rom(tool_entry.rom_id) is None
    assert [
        e.steam_app_id for e in db_steam_library_handler.get_entries(steam_user.id)
    ] == [220]


async def test_an_ignored_app_keeps_a_rom_that_has_a_file(
    steam_api: MagicMock, steam_user: User, win: Platform, store: MagicMock
):
    with_file = make_rom(win, "Tool.exe", steam_id=1)
    _store_answers(store, {1: {"type": "application"}})
    steam_api.get_owned_games.return_value = [_game(1, "Tool")]

    await sync_steam_library(steam_user)

    assert db_rom_handler.get_rom(with_file.id) is not None
    [entry] = db_steam_library_handler.get_entries(steam_user.id)
    assert entry.rom_id == with_file.id


async def test_vr_games_carry_their_tags_in_the_name(
    steam_api: MagicMock, steam_user: User, win: Platform, store: MagicMock
):
    _store_answers(
        store,
        {
            620980: {"type": "game", "categories": [{"id": 54}]},
            391220: {"type": "game", "categories": [{"id": 53}]},
        },
    )
    steam_api.get_owned_games.return_value = [
        _game(620980, "Beat Saber"),
        _game(391220, "Rise of the Tomb Raider"),
    ]

    await sync_steam_library(steam_user)

    roms = {
        rom.steam_id: rom
        for rom in (
            db_rom_handler.get_rom(e.rom_id)
            for e in db_steam_library_handler.get_entries(steam_user.id)
        )
        if rom is not None
    }
    assert roms[620980].fs_name == "Beat Saber (steam-620980) (VR) (Só VR)"
    assert roms[620980].tags == ["steam-620980", "VR", "Só VR"]
    assert roms[391220].tags == ["steam-391220", "VR"]


async def test_a_manual_rule_retags_an_existing_store_only_rom(
    steam_api: MagicMock,
    steam_user: User,
    win: Platform,
    rules: StorefrontRules,
):
    steam_api.get_owned_games.return_value = [
        _game(3914860, "Moss: The Forgotten Relic")
    ]
    await sync_steam_library(steam_user)
    cast(dict[str, Any], rules.overrides)["steam"] = {
        3914860: AppOverride(vr=StorefrontAppVR.ONLY)
    }

    await sync_steam_library(steam_user)

    [entry] = db_steam_library_handler.get_entries(steam_user.id)
    rom = db_rom_handler.get_rom(entry.rom_id)
    assert rom is not None and rom.tags == ["steam-3914860", "VR", "Só VR"]


async def test_jogos_and_vr_collections_split_the_library_by_tag(
    steam_api: MagicMock, steam_user: User, win: Platform, store: MagicMock
):
    games = db_collection_handler.add_smart_collection(
        SmartCollection(
            name="Jogos",
            description="",
            user_id=steam_user.id,
            filter_criteria={
                "platform_ids": [win.id],
                "tags": ["Só VR"],
                "tags_logic": "none",
            },
        )
    )
    vr = db_collection_handler.add_smart_collection(
        SmartCollection(
            name="VR",
            description="",
            user_id=steam_user.id,
            filter_criteria={"tags": ["VR"], "tags_logic": "any"},
        )
    )
    _store_answers(
        store,
        {
            1: {"type": "game", "categories": [{"id": 54}]},
            2: {"type": "game", "categories": [{"id": 53}]},
        },
    )
    steam_api.get_owned_games.return_value = [
        _game(1, "Only VR"),
        _game(2, "Hybrid"),
        _game(3, "Flat"),
    ]

    await sync_steam_library(steam_user)

    rom_ids = {
        e.steam_app_id: e.rom_id
        for e in db_steam_library_handler.get_entries(steam_user.id)
    }
    games_after = db_collection_handler.get_smart_collection(games.id)
    vr_after = db_collection_handler.get_smart_collection(vr.id)
    assert games_after is not None and vr_after is not None
    assert sorted(games_after.rom_ids) == sorted([rom_ids[2], rom_ids[3]])
    assert sorted(vr_after.rom_ids) == sorted([rom_ids[1], rom_ids[2]])


async def test_a_dlc_shows_on_its_game_and_not_as_a_card(
    steam_api: MagicMock,
    steam_user: User,
    win: Platform,
    rules: StorefrontRules,
):
    cast(dict[str, Any], rules.overrides)["steam"] = {
        19840: AppOverride(status=StorefrontAppStatus.DLC, parent_app_id=19830)
    }
    steam_api.get_owned_games.return_value = [
        _game(19830, "Rainbow Six 3: Gold Edition"),
        _game(19840, "Rainbow Six 3: Athena Sword"),
    ]

    result = await sync_steam_library(steam_user)

    assert (result.created, result.dlc) == (1, 1)
    [entry] = db_steam_library_handler.get_entries(steam_user.id)
    rom = db_rom_handler.get_rom(entry.rom_id)
    assert rom is not None
    [dlc] = storefront_dlcs(rom)
    assert (dlc.app_id, dlc.name) == (19840, "Rainbow Six 3: Athena Sword")
    assert dlc.store_url == "https://store.steampowered.com/app/19840"


async def test_a_game_page_lists_the_users_store_copy(
    steam_api: MagicMock, steam_user: User, editor_user: User, win: Platform
):
    steam_api.get_owned_games.return_value = [
        _game(546560, "Half-Life: Alyx", playtime=720, last_played=1_700_000_000)
    ]
    await sync_steam_library(steam_user)
    [entry] = db_steam_library_handler.get_entries(steam_user.id)
    rom = db_rom_handler.get_rom(entry.rom_id)
    assert rom is not None

    [copy] = storefront_copies(rom, steam_user.id)

    assert (copy.storefront, copy.app_id, copy.playtime_minutes) == (
        "steam",
        546560,
        720,
    )
    assert copy.launch_url == "steam://rungameid/546560"
    assert copy.last_played_at is not None
    assert storefront_copies(rom, editor_user.id) == []
