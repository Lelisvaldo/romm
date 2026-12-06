"""Linking a user's Ubisoft account and importing the PC games it owns."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Final, TypedDict, cast

from adapters.services.ubisoft import (
    UbisoftAPIError,
    UbisoftAuthError,
    UbisoftGame,
    UbisoftService,
    ubisoft_ticket_from,
)
from handler.database import db_storefront_library_handler
from handler.steam_library_handler import steam_library_platform
from handler.store_library import (
    StoreLibraryError,
    match_by_name,
    refresh_collections,
    store_only_rom,
    text_app_id,
)
from models.rom import RomStorefront
from models.storefront_account import StorefrontAccount, StorefrontLibraryEntry
from models.user import User
from utils.secret_box import UnsealError, seal, unseal

UBISOFT: Final = RomStorefront.UBISOFT.value


class UbisoftLibraryError(StoreLibraryError):
    """The Ubisoft account can't be linked or synced."""


class UbisoftSaved(TypedDict):
    # The remember-me ticket a sync signs in with.
    remember_me: str


@dataclass
class UbisoftSyncResult:
    owned: int = 0
    linked: int = 0
    created: int = 0
    removed: int = 0
    new_rom_ids: list[int] = field(default_factory=list)


def _sealed(remember_me: str) -> str:
    return seal(dict(UbisoftSaved(remember_me=remember_me)))


def _ticket_of(account: StorefrontAccount) -> str:
    try:
        return cast(UbisoftSaved, unseal(account.sealed_tokens))["remember_me"]
    except (UnsealError, KeyError) as exc:
        raise UbisoftLibraryError(
            "The Ubisoft sign-in can't be read anymore. Sign in to Ubisoft again",
            needs_sign_in=True,
        ) from exc


async def link_ubisoft_account(user: User, pasted: str) -> StorefrontAccount:
    """Link from the Ubisoft Connect remember-me ticket the user pasted."""
    ticket = ubisoft_ticket_from(pasted)
    if not ticket:
        raise UbisoftLibraryError("Paste PRODloginData from connect.ubisoft.com")
    try:
        account, _, renewed = await UbisoftService().get_library(ticket)
    except (UbisoftAuthError, UbisoftAPIError) as exc:
        raise UbisoftLibraryError(str(exc)) from exc
    return db_storefront_library_handler.save_account(
        user.id,
        UBISOFT,
        account_id=account.user_id or "ubisoft",
        username=account.name or "Ubisoft",
        sealed_tokens=_sealed(renewed),
    )


def unlink_ubisoft_account(user: User) -> None:
    rom_ids = db_storefront_library_handler.delete_account(user.id, UBISOFT)
    refresh_collections(rom_ids, "Ubisoft")


async def _games(account: StorefrontAccount) -> list[UbisoftGame]:
    ticket = _ticket_of(account)
    try:
        _, games, renewed = await UbisoftService().get_library(ticket)
    except UbisoftAuthError as exc:
        raise UbisoftLibraryError(
            f"{exc}. Sign in to Ubisoft again", needs_sign_in=True
        ) from exc
    except UbisoftAPIError as exc:
        raise UbisoftLibraryError(str(exc)) from exc
    if renewed != ticket:
        db_storefront_library_handler.update_tokens(account.id, _sealed(renewed))
    return games


async def sync_ubisoft_library(user: User) -> UbisoftSyncResult:
    """Make the user's Ubisoft library entries match the PC games the account owns.

    Raises:
        UbisoftLibraryError: No account is linked, or Ubisoft refused or failed the sync.
    """
    account = db_storefront_library_handler.get_account(user.id, UBISOFT)
    if account is None:
        raise UbisoftLibraryError(f"{user.username} has no linked Ubisoft account")
    games = {text_app_id(game.game_id): game for game in await _games(account)}

    platform = await steam_library_platform()
    known = db_storefront_library_handler.get_rom_ids_by_app_id(UBISOFT, list(games))
    new = {app_id: game for app_id, game in games.items() if app_id not in known}
    matched = match_by_name(
        {app_id: game.name for app_id, game in new.items()},
        db_storefront_library_handler.get_platform_roms_by_name(platform.id),
    )
    created = db_storefront_library_handler.add_store_only_roms(
        {
            app_id: store_only_rom(
                platform,
                RomStorefront.UBISOFT,
                title=game.name,
                store_tag=f"ubisoft-{app_id}",
                cover_url="",
            )
            for app_id, game in new.items()
            if app_id not in matched
        }
    )
    rom_ids = {**known, **matched, **created}
    result = UbisoftSyncResult(
        owned=len(games),
        linked=len(known) + len(matched),
        created=len(created),
        new_rom_ids=sorted(created.values()),
    )

    entries = [
        StorefrontLibraryEntry(
            rom_id=rom_ids[app_id],
            app_id=app_id,
            launch_ref=None,
            playtime_minutes=0,
            last_played_at=None,
        )
        for app_id, game in games.items()
        if app_id in rom_ids
    ]
    changes = db_storefront_library_handler.replace_entries(user.id, UBISOFT, entries)
    result.removed = len(changes.removed)
    db_storefront_library_handler.mark_synced(account.id, datetime.now(timezone.utc))
    refresh_collections([*created.values(), *matched.values()], "Ubisoft")
    return result
