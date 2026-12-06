"""Linking a user's Epic Games account and importing the games it owns."""

import hashlib
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Final, cast

from adapters.services.epic import (
    EpicAPIError,
    EpicAuthError,
    EpicCatalogItem,
    EpicLibraryItem,
    EpicService,
    EpicTokens,
    epic_code_from,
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
from models.rom import RomStorefront
from models.storefront_account import StorefrontAccount, StorefrontLibraryEntry
from models.user import User
from utils.secret_box import UnsealError, seal, unseal

EPIC: Final = RomStorefront.EPIC.value


class EpicLibraryError(StoreLibraryError):
    """The Epic account can't be linked or synced."""


@dataclass
class EpicSyncResult:
    owned: int = 0
    linked: int = 0
    created: int = 0
    skipped: int = 0
    removed: int = 0
    new_rom_ids: list[int] = field(default_factory=list)


def epic_app_id(catalog_item_id: str) -> int:
    """A stable 63-bit number standing in for Epic's text id as the entry's app id."""
    digest = hashlib.blake2b(catalog_item_id.encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") & ((1 << 63) - 1)


def _now() -> float:
    return time.time()


def _sealed(tokens: EpicTokens) -> str:
    return seal(dict(tokens))


def _tokens_of(account: StorefrontAccount) -> EpicTokens:
    try:
        return cast(EpicTokens, unseal(account.sealed_tokens))
    except UnsealError as exc:
        raise EpicLibraryError(
            "The Epic sign-in can't be read anymore. Sign in to Epic again",
            needs_sign_in=True,
        ) from exc


async def link_epic_account(user: User, pasted: str) -> StorefrontAccount:
    """Finish an Epic sign-in from what its redirect page showed (or the bare code)."""
    code = epic_code_from(pasted)
    if not code:
        raise EpicLibraryError(
            "Paste what Epic's page shows after the sign-in, "
            "the text with authorizationCode"
        )
    try:
        tokens = await EpicService().exchange_code(code, _now())
    except (EpicAuthError, EpicAPIError) as exc:
        raise EpicLibraryError(str(exc)) from exc
    return db_storefront_library_handler.save_account(
        user.id,
        EPIC,
        account_id=tokens["account_id"],
        username=tokens["display_name"] or tokens["account_id"],
        sealed_tokens=_sealed(tokens),
    )


def unlink_epic_account(user: User) -> None:
    rom_ids = db_storefront_library_handler.delete_account(user.id, EPIC)
    refresh_collections(rom_ids, "Epic")


async def _fresh_tokens(service: EpicService, account: StorefrontAccount) -> EpicTokens:
    tokens = _tokens_of(account)
    if not tokens_need_refresh(tokens, _now()):
        return tokens
    try:
        tokens = await service.refresh(tokens, _now())
    except EpicAuthError as exc:
        raise EpicLibraryError(
            f"{exc}. Sign in to Epic again", needs_sign_in=True
        ) from exc
    except EpicAPIError as exc:
        raise EpicLibraryError(str(exc)) from exc
    db_storefront_library_handler.update_tokens(account.id, _sealed(tokens))
    return tokens


async def _catalog(
    service: EpicService, tokens: EpicTokens, items: Sequence[EpicLibraryItem]
) -> tuple[dict[int, EpicCatalogItem], int]:
    """The catalog record of each item that is a game, and how many were not."""
    games: dict[int, EpicCatalogItem] = {}
    skipped = 0
    for item in items:
        try:
            record = await service.get_catalog_item(tokens, item)
        except EpicAPIError as exc:
            log.warning(f"Skipping Epic item {item.app_name}: {exc}")
            skipped += 1
            continue
        if record is None or not record.title or not record.is_game:
            skipped += 1
            continue
        games[epic_app_id(item.catalog_item_id)] = record
    return games, skipped


def _extras(
    games: Mapping[int, EpicCatalogItem],
    titles: Mapping[int, str],
    items: Mapping[int, EpicLibraryItem],
) -> set[int]:
    """New games named after another game of the same product, like its bonus content.

    Epic files some of these as games with no tag saying otherwise.

    Args:
        titles: The title of every game the account owns, new or already imported.
    """
    extras: set[int] = set()
    for app_id, game in games.items():
        namespace = items[app_id].namespace
        for other_id, other in titles.items():
            if (
                other
                and other_id != app_id
                and items[other_id].namespace == namespace
                and len(game.title) > len(other)
                and game.title.startswith(other)
                and not game.title[len(other)].isalnum()
            ):
                extras.add(app_id)
                break
    return extras


async def sync_epic_library(user: User) -> EpicSyncResult:
    """Make the user's Epic library entries match what their account owns.

    Raises:
        EpicLibraryError: No account is linked, or Epic refused or failed the sync.
    """
    account = db_storefront_library_handler.get_account(user.id, EPIC)
    if account is None:
        raise EpicLibraryError(f"{user.username} has no linked Epic account")

    service = EpicService()
    tokens = await _fresh_tokens(service, account)
    try:
        library = await service.get_library(tokens)
        playtime = await service.get_playtime(tokens)
    except EpicAuthError as exc:
        raise EpicLibraryError(
            f"{exc}. Sign in to Epic again", needs_sign_in=True
        ) from exc
    except EpicAPIError as exc:
        raise EpicLibraryError(str(exc)) from exc

    # One catalog item can come back once per sandbox; keep the first.
    items: dict[int, EpicLibraryItem] = {}
    for item in library:
        items.setdefault(epic_app_id(item.catalog_item_id), item)

    platform = await steam_library_platform()
    known = db_storefront_library_handler.get_rom_ids_by_app_id(EPIC, list(items))
    unknown = [item for app_id, item in items.items() if app_id not in known]
    games, skipped = await _catalog(service, tokens, unknown)
    platform_roms = db_storefront_library_handler.get_platform_roms_by_name(platform.id)
    rom_names = {rom_id: name or fs_name for rom_id, name, fs_name in platform_roms}
    titles = {
        **{app_id: rom_names.get(rom_id, "") for app_id, rom_id in known.items()},
        **{app_id: game.title for app_id, game in games.items()},
    }
    extras = _extras(games, titles, items)
    games = {app_id: game for app_id, game in games.items() if app_id not in extras}
    skipped += len(extras)

    matched = match_by_name(
        {app_id: game.title for app_id, game in games.items()}, platform_roms
    )
    created = db_storefront_library_handler.add_store_only_roms(
        {
            app_id: store_only_rom(
                platform,
                RomStorefront.EPIC,
                title=game.title,
                store_tag=f"epic-{items[app_id].app_name}",
                cover_url=game.cover_url,
            )
            for app_id, game in games.items()
            if app_id not in matched
        }
    )
    rom_ids = {**known, **matched, **created}
    result = EpicSyncResult(
        owned=len(known) + len(games),
        linked=len(known) + len(matched),
        created=len(created),
        skipped=skipped,
        new_rom_ids=sorted(created.values()),
    )

    entries = [
        StorefrontLibraryEntry(
            rom_id=rom_ids[app_id],
            app_id=app_id,
            slug=games[app_id].slug if app_id in games else None,
            launch_ref=item.launch_ref,
            playtime_minutes=playtime.get(item.app_name, 0),
            last_played_at=None,
        )
        for app_id, item in items.items()
        if app_id in rom_ids
    ]
    changes = db_storefront_library_handler.replace_entries(user.id, EPIC, entries)
    result.removed = len(changes.removed)
    db_storefront_library_handler.mark_synced(account.id, datetime.now(timezone.utc))
    refresh_collections([*created.values(), *matched.values()], "Epic")
    return result
