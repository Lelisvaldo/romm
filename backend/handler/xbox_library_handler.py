"""Linking a user's Xbox account and importing the PC games it played."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Final, cast

from adapters.services.xbox import (
    XboxAPIError,
    XboxAuthError,
    XboxService,
    XboxSession,
    XboxTokens,
    xbox_code_from,
)
from handler.database import db_storefront_library_handler
from handler.steam_library_handler import steam_library_platform
from handler.store_library import (
    StoreLibraryError,
    match_by_name,
    refresh_collections,
    store_only_rom,
)
from models.rom import RomStorefront
from models.storefront_account import StorefrontAccount, StorefrontLibraryEntry
from models.user import User
from utils.secret_box import UnsealError, seal, unseal

XBOX: Final = RomStorefront.XBOX.value


class XboxLibraryError(StoreLibraryError):
    """The Xbox account can't be linked or synced."""


@dataclass
class XboxSyncResult:
    owned: int = 0
    linked: int = 0
    created: int = 0
    removed: int = 0
    new_rom_ids: list[int] = field(default_factory=list)


def _sealed(tokens: XboxTokens) -> str:
    return seal(dict(tokens))


def _tokens_of(account: StorefrontAccount) -> XboxTokens:
    try:
        return cast(XboxTokens, unseal(account.sealed_tokens))
    except UnsealError as exc:
        raise XboxLibraryError(
            "The Xbox sign-in can't be read anymore. Sign in to Xbox again",
            needs_sign_in=True,
        ) from exc


async def link_xbox_account(user: User, pasted: str) -> StorefrontAccount:
    """Finish a Microsoft sign-in from the address (or code) the user pasted."""
    code = xbox_code_from(pasted)
    if not code:
        raise XboxLibraryError(
            "Paste the whole address Microsoft ends the sign-in on, the one with code="
        )
    try:
        tokens, session = await XboxService().sign_in(code)
    except (XboxAuthError, XboxAPIError) as exc:
        raise XboxLibraryError(str(exc)) from exc
    if not tokens["refresh_token"]:
        raise XboxLibraryError("Microsoft didn't allow staying signed in")
    return db_storefront_library_handler.save_account(
        user.id,
        XBOX,
        account_id=session.xuid,
        username=session.gamertag or session.xuid,
        sealed_tokens=_sealed(tokens),
    )


def unlink_xbox_account(user: User) -> None:
    rom_ids = db_storefront_library_handler.delete_account(user.id, XBOX)
    refresh_collections(rom_ids, "Xbox")


async def _session(service: XboxService, account: StorefrontAccount) -> XboxSession:
    try:
        tokens, session = await service.resume(_tokens_of(account))
    except XboxAuthError as exc:
        raise XboxLibraryError(
            f"{exc}. Sign in to Xbox again", needs_sign_in=True
        ) from exc
    except XboxAPIError as exc:
        raise XboxLibraryError(str(exc)) from exc
    # Microsoft rotates refresh tokens, so the new one replaces the old.
    db_storefront_library_handler.update_tokens(account.id, _sealed(tokens))
    return session


async def sync_xbox_library(user: User) -> XboxSyncResult:
    """Make the user's Xbox library entries match the PC games the account played.

    Raises:
        XboxLibraryError: No account is linked, or Xbox Live refused or failed the sync.
    """
    account = db_storefront_library_handler.get_account(user.id, XBOX)
    if account is None:
        raise XboxLibraryError(f"{user.username} has no linked Xbox account")

    service = XboxService()
    session = await _session(service, account)
    try:
        titles = {title.title_id: title for title in await service.get_titles(session)}
        minutes = await service.get_minutes_played(session, list(titles))
    except XboxAuthError as exc:
        raise XboxLibraryError(
            f"{exc}. Sign in to Xbox again", needs_sign_in=True
        ) from exc
    except XboxAPIError as exc:
        raise XboxLibraryError(str(exc)) from exc

    platform = await steam_library_platform()
    known = db_storefront_library_handler.get_rom_ids_by_app_id(XBOX, list(titles))
    new = {title_id: t for title_id, t in titles.items() if title_id not in known}
    matched = match_by_name(
        {title_id: title.name for title_id, title in new.items()},
        db_storefront_library_handler.get_platform_roms_by_name(platform.id),
    )
    created = db_storefront_library_handler.add_store_only_roms(
        {
            title_id: store_only_rom(
                platform,
                RomStorefront.XBOX,
                title=title.name,
                store_tag=f"xbox-{title_id}",
                cover_url=title.cover_url,
            )
            for title_id, title in new.items()
            if title_id not in matched
        }
    )
    rom_ids = {**known, **matched, **created}
    result = XboxSyncResult(
        owned=len(titles),
        linked=len(known) + len(matched),
        created=len(created),
        new_rom_ids=sorted(created.values()),
    )

    entries = [
        StorefrontLibraryEntry(
            rom_id=rom_ids[title_id],
            app_id=title_id,
            launch_ref=title.pfn,
            playtime_minutes=minutes.get(title_id, 0),
            last_played_at=title.last_played_at,
        )
        for title_id, title in titles.items()
        if title_id in rom_ids
    ]
    changes = db_storefront_library_handler.replace_entries(user.id, XBOX, entries)
    result.removed = len(changes.removed)
    db_storefront_library_handler.mark_synced(account.id, datetime.now(timezone.utc))
    refresh_collections([*created.values(), *matched.values()], "Xbox")
    return result
