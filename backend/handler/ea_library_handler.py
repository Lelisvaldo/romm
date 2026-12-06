"""Linking a user's EA account and importing the PC games it owns."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Final, TypedDict, cast

from adapters.services.ea import (
    EaAPIError,
    EaAuthError,
    EaGame,
    EaService,
    ea_cookies_from,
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

EA: Final = RomStorefront.EA.value


class EaLibraryError(StoreLibraryError):
    """The EA account can't be linked or synced."""


class EaSaved(TypedDict):
    # The accounts.ea.com login cookies a sync signs in with.
    cookies: dict[str, str]


@dataclass
class EaSyncResult:
    owned: int = 0
    linked: int = 0
    created: int = 0
    removed: int = 0
    new_rom_ids: list[int] = field(default_factory=list)


def _sealed(cookies: dict[str, str]) -> str:
    return seal(dict(EaSaved(cookies=cookies)))


def _cookies_of(account: StorefrontAccount) -> dict[str, str]:
    try:
        return cast(EaSaved, unseal(account.sealed_tokens))["cookies"]
    except (UnsealError, KeyError) as exc:
        raise EaLibraryError(
            "The EA sign-in can't be read anymore. Sign in to EA again",
            needs_sign_in=True,
        ) from exc


async def link_ea_account(user: User, pasted: str) -> StorefrontAccount:
    """Link from the accounts.ea.com login cookie the user pasted."""
    cookies = ea_cookies_from(pasted)
    if not cookies:
        raise EaLibraryError("Paste the remid cookie from accounts.ea.com")
    try:
        account, _, renewed = await EaService().get_library(cookies)
    except (EaAuthError, EaAPIError) as exc:
        raise EaLibraryError(str(exc)) from exc
    return db_storefront_library_handler.save_account(
        user.id,
        EA,
        account_id=account.user_id or "ea",
        username=account.display_name or "EA",
        sealed_tokens=_sealed(renewed),
    )


def unlink_ea_account(user: User) -> None:
    rom_ids = db_storefront_library_handler.delete_account(user.id, EA)
    refresh_collections(rom_ids, "EA")


async def _games(account: StorefrontAccount) -> list[EaGame]:
    cookies = _cookies_of(account)
    try:
        _, games, renewed = await EaService().get_library(cookies)
    except EaAuthError as exc:
        raise EaLibraryError(f"{exc}. Sign in to EA again", needs_sign_in=True) from exc
    except EaAPIError as exc:
        raise EaLibraryError(str(exc)) from exc
    if renewed != cookies:
        db_storefront_library_handler.update_tokens(account.id, _sealed(renewed))
    return games


async def sync_ea_library(user: User) -> EaSyncResult:
    """Make the user's EA library entries match the PC games the account owns.

    Raises:
        EaLibraryError: No account is linked, or EA refused or failed the sync.
    """
    account = db_storefront_library_handler.get_account(user.id, EA)
    if account is None:
        raise EaLibraryError(f"{user.username} has no linked EA account")
    games = {text_app_id(game.offer_id): game for game in await _games(account)}

    platform = await steam_library_platform()
    known = db_storefront_library_handler.get_rom_ids_by_app_id(EA, list(games))
    new = {app_id: game for app_id, game in games.items() if app_id not in known}
    matched = match_by_name(
        {app_id: game.name for app_id, game in new.items()},
        db_storefront_library_handler.get_platform_roms_by_name(platform.id),
    )
    created = db_storefront_library_handler.add_store_only_roms(
        {
            app_id: store_only_rom(
                platform,
                RomStorefront.EA,
                title=game.name,
                store_tag=f"ea-{app_id}",
                cover_url=game.cover_url,
            )
            for app_id, game in new.items()
            if app_id not in matched
        }
    )
    rom_ids = {**known, **matched, **created}
    result = EaSyncResult(
        owned=len(games),
        linked=len(known) + len(matched),
        created=len(created),
        new_rom_ids=sorted(created.values()),
    )

    entries = [
        StorefrontLibraryEntry(
            rom_id=rom_ids[app_id],
            app_id=app_id,
            launch_ref=game.offer_id,
            playtime_minutes=0,
            last_played_at=None,
        )
        for app_id, game in games.items()
        if app_id in rom_ids
    ]
    changes = db_storefront_library_handler.replace_entries(user.id, EA, entries)
    result.removed = len(changes.removed)
    db_storefront_library_handler.mark_synced(account.id, datetime.now(timezone.utc))
    refresh_collections([*created.values(), *matched.values()], "EA")
    return result
