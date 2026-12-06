"""Linking a user's Steam account and importing the games it owns."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Final, TypedDict, cast

from rq.exceptions import DuplicateJobError

from adapters.services.steam import SteamService, SteamWebAPIError, SteamWebApiService
from adapters.services.steam_types import (
    SteamOwnedGame,
    SteamPlayerAchievement,
    SteamPlayerSummary,
)
from config import STEAM_API_KEY
from exceptions.fs_exceptions import PlatformAlreadyExistsException
from handler.database import (
    db_collection_handler,
    db_platform_handler,
    db_rom_handler,
    db_steam_library_handler,
    db_storefront_apps_handler,
    db_storefront_library_handler,
    db_user_handler,
)
from handler.filesystem import fs_platform_handler, fs_rom_handler
from handler.metadata.steam_handler import STEAM_PLATFORMS
from handler.redis_handler import low_prio_queue, redis_lock
from handler.scan_handler import build_physical_fs_path, scan_platform
from handler.storefront_rules import (
    STOREFRONT_LIBRARY_PLATFORM,
    AppVerdict,
    StoreAppFacts,
    StorefrontRules,
    classify_steam_app,
    load_storefront_rules,
    steam_facts,
)
from logger.logger import log
from models.platform import Platform
from models.rom import Rom, RomStorefront, RomUserStatus
from models.steam_library import SteamLibraryEntry
from models.storefront_app import StorefrontApp, StorefrontAppStatus, StorefrontAppVR
from models.user import User
from tasks.registry import SYNC_STEAM_LIBRARIES_SPEC
from utils import int_or_none
from utils.filesystem import sanitize_filename

# Store-only games sit in a folder no scan lists, like physical games do.
STEAM: Final = RomStorefront.STEAM.value
STEAM_FS_SUBDIR: Final = ".steam"
STEAM_LIBRARY_PLATFORM: Final = STOREFRONT_LIBRARY_PLATFORM
# Long enough for another sync to finish creating the platform, metadata lookup included.
STEAM_LIBRARY_PLATFORM_LOCK_TIMEOUT_SECONDS: Final = 300

STEAM_ID64_RE: Final = re.compile(r"^7656119\d{10}$")

# How long a store's word on an app holds before the next sync asks again.
STOREFRONT_APP_RECHECK_AFTER: Final = timedelta(days=30)
# Classified apps written per batch, so a sync cut short keeps what it learned.
STOREFRONT_APP_SAVE_BATCH: Final = 20


class SteamLibraryError(Exception):
    """A Steam account can't be linked or synced, worded for the user."""


@dataclass
class SteamSyncResult:
    owned: int = 0
    linked: int = 0
    created: int = 0
    removed: int = 0
    # Owned apps that get no card: ignored ones and DLC.
    ignored: int = 0
    dlc: int = 0
    # Store-only roms no metadata source matched yet, new ones included.
    unmatched_rom_ids: list[int] = field(default_factory=list)


# Reads per achievements job, so a large first read stays within the job's
# timeout and the rest are read after the next library sync.
STEAM_ACHIEVEMENT_READS_PER_SYNC: Final[int] = 100
# Failed reads in a row that mean Steam itself is struggling.
STEAM_ACHIEVEMENT_FAILURES_IN_A_ROW: Final[int] = 3
# A failed job keeps its fixed id this long, which must not block the next one.
STEAM_ACHIEVEMENTS_SYNC_FAILURE_TTL_SECONDS: Final[int] = 300


class SteamEarnedAchievement(TypedDict):
    api_name: str
    # Epoch seconds.
    unlock_time: int


class SteamUserGameProgression(TypedDict):
    rom_steam_id: int
    # The game's last-played time and playtime when its unlocks were read, to
    # skip it until it is played again.
    rtime_last_played: int | None
    playtime_forever: int
    num_achievements: int
    num_unlocked: int
    earned_achievements: list[SteamEarnedAchievement]


class SteamUserProgression(TypedDict):
    total: int
    results: list[SteamUserGameProgression]


def is_steam_game_completed(progression: SteamUserGameProgression) -> bool:
    """Whether every achievement of the game is unlocked."""
    return 0 < progression["num_achievements"] == progression["num_unlocked"]


def steam_web_api() -> SteamWebApiService:
    if not STEAM_API_KEY:
        raise SteamLibraryError("Set STEAM_API_KEY to import Steam libraries")
    return SteamWebApiService()


async def resolve_steam_account(steam_id: str) -> SteamPlayerSummary:
    """Describe the account a signed-in SteamID64 belongs to."""
    if not STEAM_ID64_RE.match(steam_id):
        raise SteamLibraryError(f"{steam_id!r} isn't a SteamID64")
    try:
        summary = await steam_web_api().get_player_summary(steam_id)
    except SteamWebAPIError as exc:
        raise SteamLibraryError(str(exc)) from exc

    if summary is None:
        raise SteamLibraryError(f"No Steam account has the ID {steam_id}")
    return summary


def _refresh_ownership_collections(user_id: int, app_ids: Sequence[int]) -> None:
    """Follow a change in what a user owns into their smart collections filtering on it."""
    try:
        db_collection_handler.refresh_smart_collections_for_roms(
            db_steam_library_handler.get_rom_ids_by_app_ids(app_ids),
            membership_only=True,
            user_id=user_id,
            criterion="owned_on_steam",
        )
    except Exception as e:
        # The ownership change is committed, so a stale count is the worst this costs.
        log.error(f"Couldn't refresh smart collections for Steam apps {app_ids}: {e}")


def _refresh_library_collections(rom_ids: Sequence[int]) -> None:
    """Follow roms added to the library into every smart collection they match."""
    if not rom_ids:
        return
    try:
        db_collection_handler.refresh_smart_collections_for_roms(rom_ids)
    except Exception as e:
        # The roms are committed, so a stale count is the worst this costs.
        log.error(f"Couldn't refresh smart collections for new Steam roms: {e}")


def _forget_library(user_id: int) -> None:
    _refresh_ownership_collections(
        user_id, db_steam_library_handler.delete_entries(user_id)
    )
    db_storefront_library_handler.delete_account(user_id, STEAM)


def link_steam_profile(user: User, summary: SteamPlayerSummary) -> User:
    """Link the Steam account `summary` describes, forgetting another one's games."""
    previous = user.steam_id
    # The account changes first, so a sync of the previous one discards its result.
    switched = previous != summary["steamid"]
    changes: dict[str, object] = {
        "steam_id": summary["steamid"],
        "steam_persona_name": summary["personaname"],
    }
    if switched:
        changes["steam_progression"] = {}
    linked = db_user_handler.update_user(user.id, changes)
    if previous and switched:
        _forget_library(user.id)
    return linked


def unlink_steam_profile(user: User) -> User:
    """Unlink a user's Steam account and forget which games it owns."""
    unlinked = db_user_handler.update_user(
        user.id,
        {"steam_id": None, "steam_persona_name": None, "steam_progression": {}},
    )
    _forget_library(user.id)
    return unlinked


async def steam_library_platform() -> Platform:
    """The platform store-only Steam games go on, creating its folder if needed."""
    platform = db_platform_handler.get_platform_by_slug(STEAM_LIBRARY_PLATFORM)
    if platform is not None:
        return platform

    fs_slug = STEAM_LIBRARY_PLATFORM.value
    # Platform slugs aren't unique, so two first syncs would each add one.
    try:
        async with redis_lock(
            f"steam_library_platform:{fs_slug}",
            timeout_seconds=STEAM_LIBRARY_PLATFORM_LOCK_TIMEOUT_SECONDS,
        ):
            platform = db_platform_handler.get_platform_by_slug(STEAM_LIBRARY_PLATFORM)
            if platform is not None:
                return platform

            try:
                await fs_platform_handler.add_platform(fs_slug=fs_slug)
            except PlatformAlreadyExistsException:
                pass
            except OSError as exc:
                raise SteamLibraryError(
                    f"Could not create the {fs_slug!r} platform folder for Steam games"
                ) from exc

            return db_platform_handler.add_platform(
                await scan_platform(fs_slug, [fs_slug])
            )
    except TimeoutError as exc:
        raise SteamLibraryError(
            f"Timed out creating the {fs_slug!r} platform for Steam games"
        ) from exc


def _owned_game_name(game: SteamOwnedGame) -> str:
    return game.get("name") or f"Steam app {game['appid']}"


def _store_only_fs_name(game: SteamOwnedGame, tags: Sequence[str]) -> str:
    # The steam tag lets the Steam provider match by id, as it does for files,
    # and the others survive a rescan, which reads tags off the name.
    labels = "".join(f" ({tag})" for tag in tags)
    return sanitize_filename(
        f"{_owned_game_name(game)} (steam-{game['appid']}){labels}"
    )


def _store_only_name_and_tags(
    game: SteamOwnedGame, tags: Sequence[str]
) -> tuple[str, list[str]]:
    fs_name = _store_only_fs_name(game, tags)
    return fs_name, fs_rom_handler.parse_tags(fs_name).other_tags


def _store_only_rom(
    platform: Platform, game: SteamOwnedGame, tags: Sequence[str]
) -> Rom:
    app_id = game["appid"]
    fs_name, fs_tags = _store_only_name_and_tags(game, tags)
    return Rom(
        platform_id=platform.id,
        fs_name=fs_name,
        tags=fs_tags,
        fs_path=build_physical_fs_path(platform, subdir=STEAM_FS_SUBDIR),
        fs_size_bytes=0,
        name=_owned_game_name(game),
        steam_id=app_id,
        storefront=RomStorefront.STEAM,
        url_cover="",
        url_manual="",
        url_screenshots=[],
    )


def _last_played(game: SteamOwnedGame) -> datetime | None:
    # Steam sends 0 for a game never played.
    timestamp = game.get("rtime_last_played")
    return datetime.fromtimestamp(timestamp, timezone.utc) if timestamp else None


def _as_utc(value: datetime | None) -> datetime | None:
    # MariaDB reads timezone-aware columns back naive.
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)


def _stored_facts(app: StorefrontApp) -> StoreAppFacts:
    return StoreAppFacts(
        found=app.store_found,
        app_type=app.store_type,
        category_ids=frozenset(app.store_category_ids or []),
        genres=frozenset(app.store_genres or []),
        parent_app_id=app.store_parent_app_id,
    )


def _store_facts(app: StorefrontApp, facts: StoreAppFacts, now: datetime) -> None:
    app.store_found = facts.found
    app.store_type = facts.app_type
    app.store_category_ids = sorted(facts.category_ids)
    app.store_genres = sorted(facts.genres)
    app.store_parent_app_id = facts.parent_app_id
    app.checked_at = now


def _new_storefront_app(app_id: int) -> StorefrontApp:
    return StorefrontApp(
        storefront=RomStorefront.STEAM.value,
        app_id=app_id,
        store_category_ids=[],
        store_genres=[],
        status=StorefrontAppStatus.GAME,
        vr=StorefrontAppVR.NONE,
    )


async def classify_steam_apps(
    games: Sequence[SteamOwnedGame], rules: StorefrontRules
) -> dict[int, AppVerdict]:
    """Classify each owned app, asking the store about the ones it wasn't asked lately."""
    storefront = RomStorefront.STEAM.value
    known = db_storefront_apps_handler.get_apps(
        storefront, [game["appid"] for game in games]
    )
    store = SteamService()
    now = datetime.now(timezone.utc)
    stale_before = now - STOREFRONT_APP_RECHECK_AFTER
    verdicts: dict[int, AppVerdict] = {}
    pending: list[StorefrontApp] = []
    for game in games:
        app_id = game["appid"]
        app = known.get(app_id) or _new_storefront_app(app_id)
        checked_at = _as_utc(app.checked_at)
        if checked_at is None or checked_at < stale_before:
            lookup = await store.lookup_app(app_id)
            if lookup is not None:
                _store_facts(app, steam_facts(lookup.details, found=lookup.found), now)

        name = _owned_game_name(game)
        verdict = classify_steam_app(
            name, _stored_facts(app), rules.override_for(storefront, app_id)
        )
        verdicts[app_id] = verdict
        app.name = name
        app.status = verdict.status
        app.reason = verdict.reason
        app.vr = verdict.vr
        app.parent_app_id = verdict.parent_app_id
        pending.append(app)
        if len(pending) >= STOREFRONT_APP_SAVE_BATCH:
            db_storefront_apps_handler.save_apps(pending)
            pending = []
    db_storefront_apps_handler.save_apps(pending)
    return verdicts


async def sync_steam_library(user: User) -> SteamSyncResult:
    """Make the user's Steam library entries match what their account owns.

    Raises:
        SteamLibraryError: The account isn't linked, Steam can't list its games,
            or the account changed during the sync.
    """
    steam_id = user.steam_id
    if not steam_id:
        raise SteamLibraryError(f"{user.username} has no linked Steam account")

    try:
        games = await steam_web_api().get_owned_games(steam_id)
    except SteamWebAPIError as exc:
        raise SteamLibraryError(str(exc)) from exc
    if games is None:
        raise SteamLibraryError(
            "Steam keeps this account's games private. Set the profile's "
            "Game details to Public in Steam's privacy settings"
        )

    rules = load_storefront_rules()
    verdicts = await classify_steam_apps(games, rules)
    platform = await steam_library_platform()
    rom_ids = db_steam_library_handler.get_rom_ids_by_steam_app_id(
        [slug.value for slug in STEAM_PLATFORMS],
        [game["appid"] for game in games],
    )
    result = SteamSyncResult(owned=len(games))

    # An app that isn't a game loses its store-only card; a file keeps its rom.
    excluded = {
        app_id: verdict
        for app_id, verdict in verdicts.items()
        if verdict.status != StorefrontAppStatus.GAME
    }
    result.ignored = sum(
        v.status == StorefrontAppStatus.IGNORED for v in excluded.values()
    )
    result.dlc = len(excluded) - result.ignored
    deleted_ids = db_steam_library_handler.delete_store_only_roms(
        [rom_ids[app_id] for app_id in excluded if app_id in rom_ids]
    )
    deleted = set(deleted_ids)
    rom_ids = {
        app_id: rom_id for app_id, rom_id in rom_ids.items() if rom_id not in deleted
    }
    games_kept = [game for game in games if game["appid"] not in excluded]
    result.linked = len(rom_ids)

    tags = {game["appid"]: rules.tags_for(verdicts[game["appid"]]) for game in games}
    renamed_ids = db_steam_library_handler.rename_store_only_roms(
        {
            rom_ids[game["appid"]]: _store_only_name_and_tags(game, tags[game["appid"]])
            for game in games_kept
            if game["appid"] in rom_ids
        }
    )

    store_only = db_steam_library_handler.add_store_only_roms(
        [
            _store_only_rom(platform, game, tags[game["appid"]])
            for game in games_kept
            if game["appid"] not in rom_ids
        ]
    )
    rom_ids.update(store_only.rom_ids)
    result.created = len(store_only.created_ids)

    entries = [
        SteamLibraryEntry(
            rom_id=rom_ids[game["appid"]],
            steam_app_id=game["appid"],
            playtime_minutes=game.get("playtime_forever", 0),
            last_played_at=_last_played(game),
        )
        for game in games
        if game["appid"] in rom_ids
    ]

    changes = db_steam_library_handler.replace_entries(user.id, steam_id, entries)
    if changes is None:
        raise SteamLibraryError(
            f"{user.username}'s Steam account changed during the sync"
        )
    result.removed = len(changes.removed)
    _refresh_ownership_collections(user.id, [*changes.added, *changes.removed])
    _refresh_library_collections([*store_only.created_ids, *renamed_ids, *deleted_ids])
    result.unmatched_rom_ids = (
        db_steam_library_handler.get_unmatched_store_only_rom_ids(
            [entry.rom_id for entry in entries]
        )
    )
    _mark_synced(user, steam_id)
    queue_steam_achievements_sync(user.id)
    return result


def _mark_synced(user: User, steam_id: str) -> None:
    # Steam needs no tokens; the row only records when the library was read.
    account = db_storefront_library_handler.save_account(
        user.id,
        STEAM,
        account_id=steam_id,
        username=user.steam_persona_name or "",
        sealed_tokens="",
    )
    db_storefront_library_handler.mark_synced(account.id, datetime.now(timezone.utc))


def _last_played_epoch(entry: SteamLibraryEntry) -> int | None:
    return int(entry.last_played_at.timestamp()) if entry.last_played_at else None


def _game_progression(
    entry: SteamLibraryEntry, achievements: list[SteamPlayerAchievement]
) -> SteamUserGameProgression:
    # Steam's reply arrives even when it strays, and this must pass `UserSchema`.
    named = [
        a
        for a in achievements
        if isinstance(a, dict) and isinstance(a.get("apiname"), str) and a["apiname"]
    ]
    earned = [
        SteamEarnedAchievement(
            # Steam's own "unknown" unlock time is 0.
            api_name=a["apiname"],
            unlock_time=int_or_none(a.get("unlocktime")) or 0,
        )
        for a in named
        if a.get("achieved") == 1
    ]
    return SteamUserGameProgression(
        rom_steam_id=entry.steam_app_id,
        rtime_last_played=_last_played_epoch(entry),
        playtime_forever=entry.playtime_minutes,
        num_achievements=len(named),
        num_unlocked=len(earned),
        earned_achievements=earned,
    )


async def get_steam_progression(
    steam_id: str,
    entries: Sequence[SteamLibraryEntry],
    current: SteamUserProgression | None,
) -> SteamUserProgression:
    """Read the unlocks of the played games in `entries`, up to a budget per sync."""
    known_results = current.get("results", []) if current else []
    current_by_app_id = {p["rom_steam_id"]: p for p in known_results}
    api = steam_web_api()
    results: list[SteamUserGameProgression] = []
    reads = failures_in_a_row = 0
    private = False
    for entry in entries:
        if not entry.playtime_minutes:
            continue

        result = current_by_app_id.get(entry.steam_app_id)
        unchanged = (
            result
            and result["rtime_last_played"] == _last_played_epoch(entry)
            and result["playtime_forever"] == entry.playtime_minutes
        )
        if not (
            unchanged
            or private
            or reads >= STEAM_ACHIEVEMENT_READS_PER_SYNC
            or failures_in_a_row >= STEAM_ACHIEVEMENT_FAILURES_IN_A_ROW
        ):
            reads += 1
            try:
                achievements = await api.get_player_achievements(
                    steam_id, entry.steam_app_id
                )
            except SteamWebAPIError as exc:
                failures_in_a_row += 1
                log.warning(
                    f"Couldn't read achievements for Steam app {entry.steam_app_id}: {exc}"
                )
            else:
                failures_in_a_row = 0
                if achievements is None:
                    private = True
                else:
                    result = _game_progression(entry, achievements)
        if result:
            results.append(result)

    return SteamUserProgression(total=len(results), results=results)


async def sync_steam_achievements(user: User) -> None:
    """Store the user's unlocks and mark each fully unlocked game as completed."""
    steam_id = user.steam_id
    if not steam_id:
        return

    current = cast(SteamUserProgression | None, user.steam_progression)
    progression = await get_steam_progression(
        steam_id, db_steam_library_handler.get_entries(user.id), current
    )
    if progression != current and not db_steam_library_handler.replace_progression(
        user.id, steam_id, progression
    ):
        return

    # Applied on every run, so a copy matched since the last unlock is completed too.
    completed = [
        game["rom_steam_id"]
        for game in progression["results"]
        if is_steam_game_completed(game)
    ]
    statuses = dict.fromkeys(
        db_steam_library_handler.get_rom_ids_by_app_ids(completed),
        RomUserStatus.COMPLETED_100,
    )
    db_rom_handler.set_rom_user_statuses(user.id, statuses)


def queue_steam_achievements_sync(user_id: int) -> None:
    """Read the user's unlocks in a job of their own, at most one at a time."""
    try:
        low_prio_queue.enqueue(
            "tasks.scheduled.sync_steam_libraries.sync_steam_achievements_job",
            kwargs={"user_id": user_id},
            job_id=f"steam_achievements_sync_{user_id}",
            unique=True,
            job_timeout=SYNC_STEAM_LIBRARIES_SPEC.timeout,
            result_ttl=0,
            # Not 0: RQ reads a stored 0 back as unset, which means a year.
            failure_ttl=STEAM_ACHIEVEMENTS_SYNC_FAILURE_TTL_SECONDS,
            meta={"task_name": "Steam achievements sync"},
        )
    except DuplicateJobError:
        pass
    except Exception:  # noqa: BLE001 - the next library sync queues it again
        log.exception("Failed to queue a Steam achievements sync")
