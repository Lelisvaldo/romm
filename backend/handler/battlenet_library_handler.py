"""Linking a user's Battle.net account and importing the games it owns."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Final, TypedDict, cast

from adapters.services.battlenet import (
    BattlenetAPIError,
    BattlenetAuthError,
    BattlenetService,
    BattlenetTitle,
    parse_pasted_list,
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

BATTLENET: Final = RomStorefront.BATTLENET.value
# The account site names no account, and a user links only one.
BATTLENET_ACCOUNT_ID: Final = "battlenet"
BATTLENET_USERNAME: Final = "Battle.net"


class BattlenetLibraryError(StoreLibraryError):
    """The Battle.net account can't be linked or synced."""


class BattlenetSaved(TypedDict):
    # The login cookie a sync signs in with, or "" for a pasted list.
    cookie: str
    # The games of the last pasted list, as [title id, name, product code].
    titles: list[list[str | int | None]]


@dataclass
class BattlenetSyncResult:
    owned: int = 0
    linked: int = 0
    created: int = 0
    removed: int = 0
    new_rom_ids: list[int] = field(default_factory=list)


def _sealed(saved: BattlenetSaved) -> str:
    return seal(dict(saved))


def _saved_of(account: StorefrontAccount) -> BattlenetSaved:
    try:
        return cast(BattlenetSaved, unseal(account.sealed_tokens))
    except UnsealError as exc:
        raise BattlenetLibraryError(
            "The Battle.net sign-in can't be read anymore. Sign in to Battle.net again",
            needs_sign_in=True,
        ) from exc


async def link_battlenet_account(user: User, pasted: str) -> StorefrontAccount:
    """Link from a pasted game list (imported once) or a login cookie (kept)."""
    text = pasted.strip()
    if not text:
        raise BattlenetLibraryError(
            "Paste the game list from account.battle.net, or the BA-tassadar cookie"
        )
    cookie = ""
    try:
        titles = parse_pasted_list(text)
        if titles is None:
            # Checked now, so a cookie that doesn't sign in never gets saved.
            _, cookie = await BattlenetService().get_titles(text)
    except (BattlenetAuthError, BattlenetAPIError) as exc:
        raise BattlenetLibraryError(str(exc)) from exc
    saved = BattlenetSaved(
        cookie=cookie,
        titles=[[t.title_id, t.name, t.product] for t in titles or []],
    )
    return db_storefront_library_handler.save_account(
        user.id,
        BATTLENET,
        account_id=BATTLENET_ACCOUNT_ID,
        username=BATTLENET_USERNAME,
        sealed_tokens=_sealed(saved),
    )


def unlink_battlenet_account(user: User) -> None:
    rom_ids = db_storefront_library_handler.delete_account(user.id, BATTLENET)
    refresh_collections(rom_ids, "Battle.net")


async def _titles(account: StorefrontAccount) -> list[BattlenetTitle]:
    saved = _saved_of(account)
    if not saved["cookie"]:
        return [
            BattlenetTitle(
                int(cast(int, title_id)), str(name), product and str(product)
            )
            for title_id, name, product in saved["titles"]
        ]
    try:
        titles, cookie = await BattlenetService().get_titles(saved["cookie"])
    except BattlenetAuthError as exc:
        raise BattlenetLibraryError(
            f"{exc}. Sign in to Battle.net again", needs_sign_in=True
        ) from exc
    except BattlenetAPIError as exc:
        raise BattlenetLibraryError(str(exc)) from exc
    if cookie != saved["cookie"]:
        db_storefront_library_handler.update_tokens(
            account.id, _sealed(BattlenetSaved(cookie=cookie, titles=[]))
        )
    return titles


async def sync_battlenet_library(user: User) -> BattlenetSyncResult:
    """Make the user's Battle.net library entries match the games the account owns.

    Raises:
        BattlenetLibraryError: No account is linked, or Battle.net refused or failed the sync.
    """
    account = db_storefront_library_handler.get_account(user.id, BATTLENET)
    if account is None:
        raise BattlenetLibraryError(f"{user.username} has no linked Battle.net account")
    titles = {title.title_id: title for title in await _titles(account)}

    platform = await steam_library_platform()
    known = db_storefront_library_handler.get_rom_ids_by_app_id(BATTLENET, list(titles))
    new = {title_id: t for title_id, t in titles.items() if title_id not in known}
    matched = match_by_name(
        {title_id: title.name for title_id, title in new.items()},
        db_storefront_library_handler.get_platform_roms_by_name(platform.id),
    )
    created = db_storefront_library_handler.add_store_only_roms(
        {
            title_id: store_only_rom(
                platform,
                RomStorefront.BATTLENET,
                title=title.name,
                store_tag=f"battlenet-{title_id}",
                cover_url="",
            )
            for title_id, title in new.items()
            if title_id not in matched
        }
    )
    rom_ids = {**known, **matched, **created}
    result = BattlenetSyncResult(
        owned=len(titles),
        linked=len(known) + len(matched),
        created=len(created),
        new_rom_ids=sorted(created.values()),
    )

    entries = [
        StorefrontLibraryEntry(
            rom_id=rom_ids[title_id],
            app_id=title_id,
            launch_ref=title.product,
            playtime_minutes=0,
            last_played_at=None,
        )
        for title_id, title in titles.items()
        if title_id in rom_ids
    ]
    changes = db_storefront_library_handler.replace_entries(user.id, BATTLENET, entries)
    result.removed = len(changes.removed)
    db_storefront_library_handler.mark_synced(account.id, datetime.now(timezone.utc))
    refresh_collections([*created.values(), *matched.values()], "Battle.net")
    return result
