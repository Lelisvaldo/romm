"""Linking a user's GOG account and importing the games it owns."""

import time
from collections.abc import Sequence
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
from handler.database import db_storefront_library_handler
from handler.steam_library_handler import steam_library_platform
from handler.store_library import (
    StoreLibraryError,
    match_by_name,
    refresh_collections,
    store_only_rom,
)
from logger.logger import log
from models.platform import Platform
from models.rom import Rom, RomStorefront
from models.storefront_account import StorefrontAccount, StorefrontLibraryEntry
from models.user import User
from utils.secret_box import UnsealError, seal, unseal

GOG: Final = RomStorefront.GOG.value
# Catalog types that are a game of their own; DLC, packs and films are not.
GOG_GAME_TYPES: Final = frozenset({"game", "mod"})


class GogLibraryError(StoreLibraryError):
    """The GOG account can't be linked or synced."""


@dataclass
class GogSyncResult:
    owned: int = 0
    linked: int = 0
    created: int = 0
    skipped: int = 0
    removed: int = 0
    new_rom_ids: list[int] = field(default_factory=list)


def _now() -> float:
    return time.time()


def _sealed(tokens: GogTokens) -> str:
    return seal(dict(tokens))


def _tokens_of(account: StorefrontAccount) -> GogTokens:
    try:
        return cast(GogTokens, unseal(account.sealed_tokens))
    except UnsealError as exc:
        raise GogLibraryError(
            "The GOG sign-in can't be read anymore. Sign in to GOG again",
            needs_sign_in=True,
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
    refresh_collections(rom_ids, "GOG")


async def _fresh_tokens(service: GogService, account: StorefrontAccount) -> GogTokens:
    tokens = _tokens_of(account)
    if not tokens_need_refresh(tokens, _now()):
        return tokens
    try:
        tokens = await service.refresh(tokens, _now())
    except GogAuthError as exc:
        raise GogLibraryError(
            f"{exc}. Sign in to GOG again", needs_sign_in=True
        ) from exc
    except GogAPIError as exc:
        raise GogLibraryError(str(exc)) from exc
    db_storefront_library_handler.update_tokens(account.id, _sealed(tokens))
    return tokens


def _store_only_rom(platform: Platform, release: GogRelease) -> Rom:
    return store_only_rom(
        platform,
        RomStorefront.GOG,
        title=release.title,
        store_tag=f"gog-{release.product_id}",
        cover_url=release.cover_url,
    )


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
        raise GogLibraryError(
            f"{exc}. Sign in to GOG again", needs_sign_in=True
        ) from exc
    except GogAPIError as exc:
        raise GogLibraryError(str(exc)) from exc

    result = GogSyncResult(owned=len(owned))
    platform = await steam_library_platform()
    known = db_storefront_library_handler.get_rom_ids_by_app_id(GOG, owned)
    unknown = [product_id for product_id in owned if product_id not in known]
    releases, result.skipped = await _releases(service, unknown)

    matched = match_by_name(
        {product_id: release.title for product_id, release in releases.items()},
        db_storefront_library_handler.get_platform_roms_by_name(platform.id),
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
    refresh_collections([*created.values(), *matched.values()], "GOG")
    return result
