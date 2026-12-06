"""Linking a user's GOG account and importing the games it owns."""

import re
import time
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Final, cast

from adapters.services.gog import (
    GogAPIError,
    GogAuthError,
    GogGameStats,
    GogRelease,
    GogService,
    GogTokens,
    gog_code_from,
    tokens_need_refresh,
)
from handler.database import (
    db_collection_handler,
    db_storefront_library_handler,
)
from handler.filesystem import fs_rom_handler
from handler.scan_handler import build_physical_fs_path
from handler.steam_library_handler import steam_library_platform
from logger.logger import log
from models.platform import Platform
from models.rom import Rom, RomStorefront
from models.storefront_account import StorefrontAccount, StorefrontLibraryEntry
from models.user import User
from utils.filesystem import sanitize_filename
from utils.secret_box import UnsealError, seal, unseal

GOG: Final = RomStorefront.GOG.value
GOG_FS_SUBDIR: Final = ".gog"
# Catalog types that are a game of their own; DLC, packs and films are not.
GOG_GAME_TYPES: Final = frozenset({"game", "mod"})
_TRADEMARKS_RE: Final = re.compile(r"[™®©]")
_NON_ALNUM_RE: Final = re.compile(r"[^0-9a-z]+")


class GogLibraryError(Exception):
    """The account can't be linked or synced; the message says why."""


@dataclass
class GogSyncResult:
    owned: int = 0
    linked: int = 0
    created: int = 0
    skipped: int = 0
    removed: int = 0
    new_rom_ids: list[int] = field(default_factory=list)


def game_name_key(name: str) -> str:
    """A name reduced to letters and digits, so two stores' spellings meet."""
    folded = unicodedata.normalize("NFKD", _TRADEMARKS_RE.sub("", name))
    ascii_name = folded.encode("ascii", "ignore").decode().casefold()
    return _NON_ALNUM_RE.sub("", ascii_name)


def _now() -> float:
    return time.time()


def _sealed(tokens: GogTokens) -> str:
    return seal(dict(tokens))


def _tokens_of(account: StorefrontAccount) -> GogTokens:
    try:
        return cast(GogTokens, unseal(account.sealed_tokens))
    except UnsealError as exc:
        raise GogLibraryError(
            "The GOG sign-in can't be read anymore. Sign in to GOG again"
        ) from exc


async def link_gog_account(user: User, pasted: str) -> StorefrontAccount:
    """Finish a GOG sign-in from the address (or code) the user pasted."""
    code = gog_code_from(pasted)
    if not code:
        raise GogLibraryError(
            "Paste the whole address GOG ends the sign-in on, the one with code="
        )
    service = GogService()
    try:
        tokens = await service.exchange_code(code, _now())
        gog_user = await service.get_user(tokens)
    except (GogAuthError, GogAPIError) as exc:
        raise GogLibraryError(str(exc)) from exc
    return db_storefront_library_handler.save_account(
        user.id,
        GOG,
        account_id=gog_user.user_id,
        username=gog_user.username,
        sealed_tokens=_sealed(tokens),
    )


def unlink_gog_account(user: User) -> None:
    rom_ids = db_storefront_library_handler.delete_account(user.id, GOG)
    _refresh_collections(rom_ids)


def _refresh_collections(rom_ids: Sequence[int]) -> None:
    if not rom_ids:
        return
    try:
        db_collection_handler.refresh_smart_collections_for_roms(list(rom_ids))
    except Exception as e:
        # The roms are committed, so a stale count is the worst this costs.
        log.error(f"Couldn't refresh smart collections for GOG roms: {e}")


async def _fresh_tokens(service: GogService, account: StorefrontAccount) -> GogTokens:
    tokens = _tokens_of(account)
    if not tokens_need_refresh(tokens, _now()):
        return tokens
    try:
        tokens = await service.refresh(tokens, _now())
    except GogAuthError as exc:
        raise GogLibraryError(f"{exc}. Sign in to GOG again") from exc
    except GogAPIError as exc:
        raise GogLibraryError(str(exc)) from exc
    db_storefront_library_handler.update_tokens(account.id, _sealed(tokens))
    return tokens


def _store_only_rom(platform: Platform, release: GogRelease) -> Rom:
    # The gog tag keeps two games sharing a title apart on disk.
    fs_name = sanitize_filename(f"{release.title} (gog-{release.product_id})")
    return Rom(
        platform_id=platform.id,
        fs_name=fs_name,
        tags=fs_rom_handler.parse_tags(fs_name).other_tags,
        fs_path=build_physical_fs_path(platform, subdir=GOG_FS_SUBDIR),
        fs_size_bytes=0,
        name=release.title,
        storefront=RomStorefront.GOG,
        url_cover=release.cover_url,
        url_manual="",
        url_screenshots=[],
    )


def _match_by_name(
    releases: Mapping[int, GogRelease], roms: Sequence[tuple[int, str | None, str]]
) -> dict[int, int]:
    """Each release's rom with the same name, preferring one with a file."""
    by_key: dict[str, int] = {}
    for rom_id, name, fs_name in roms:
        key = game_name_key(name or fs_rom_handler.get_file_name_with_no_tags(fs_name))
        if key:
            by_key.setdefault(key, rom_id)
    matched: dict[int, int] = {}
    for product_id, release in releases.items():
        match = by_key.get(game_name_key(release.title))
        if match is not None:
            matched[product_id] = match
    return matched


async def _releases(
    service: GogService, product_ids: Sequence[int]
) -> tuple[dict[int, GogRelease], int]:
    """The catalog record of each product that is a game, and how many were not."""
    games: dict[int, GogRelease] = {}
    skipped = 0
    for product_id in product_ids:
        try:
            release = await service.get_release(product_id)
        except GogAPIError as exc:
            log.warning(f"Skipping GOG product {product_id}: {exc}")
            skipped += 1
            continue
        if (
            release is None
            or not release.title
            or release.release_type not in GOG_GAME_TYPES
            or not release.visible_in_library
        ):
            skipped += 1
            continue
        games[product_id] = release
    return games, skipped


async def sync_gog_library(user: User) -> GogSyncResult:
    """Make the user's GOG library entries match what their account owns.

    Raises:
        GogLibraryError: No account is linked, or GOG refused or failed the sync.
    """
    account = db_storefront_library_handler.get_account(user.id, GOG)
    if account is None:
        raise GogLibraryError(f"{user.username} has no linked GOG account")

    service = GogService()
    tokens = await _fresh_tokens(service, account)
    try:
        owned = await service.get_owned_ids(tokens)
        stats = await service.get_stats(tokens, account.username)
    except GogAuthError as exc:
        raise GogLibraryError(f"{exc}. Sign in to GOG again") from exc
    except GogAPIError as exc:
        raise GogLibraryError(str(exc)) from exc

    result = GogSyncResult(owned=len(owned))
    platform = await steam_library_platform()
    known = db_storefront_library_handler.get_rom_ids_by_app_id(GOG, owned)
    unknown = [product_id for product_id in owned if product_id not in known]
    releases, result.skipped = await _releases(service, unknown)

    matched = _match_by_name(
        releases, db_storefront_library_handler.get_platform_roms_by_name(platform.id)
    )
    created = db_storefront_library_handler.add_store_only_roms(
        {
            product_id: _store_only_rom(platform, release)
            for product_id, release in releases.items()
            if product_id not in matched
        }
    )
    rom_ids = {**known, **matched, **created}
    result.linked = len(known) + len(matched)
    result.created = len(created)
    result.new_rom_ids = sorted(created.values())

    entries = [
        StorefrontLibraryEntry(
            rom_id=rom_ids[product_id],
            app_id=product_id,
            slug=releases[product_id].slug if product_id in releases else None,
            playtime_minutes=stats.get(
                product_id, GogGameStats(0, None)
            ).playtime_minutes,
            last_played_at=stats.get(product_id, GogGameStats(0, None)).last_played_at,
        )
        for product_id in owned
        if product_id in rom_ids
    ]
    changes = db_storefront_library_handler.replace_entries(user.id, GOG, entries)
    result.removed = len(changes.removed)
    db_storefront_library_handler.mark_synced(account.id, datetime.now(timezone.utc))
    _refresh_collections([*created.values(), *matched.values()])
    return result
