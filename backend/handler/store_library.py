"""Pieces every store library import shares: name matching and store-only roms."""

import hashlib
import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Final

from handler.database import db_collection_handler
from handler.filesystem import fs_rom_handler
from handler.scan_handler import build_physical_fs_path
from logger.logger import log
from models.platform import Platform
from models.rom import Rom, RomStorefront
from utils.filesystem import sanitize_filename

_TRADEMARKS_RE: Final = re.compile(r"[™®©]")
_NON_ALNUM_RE: Final = re.compile(r"[^0-9a-z]+")


class StoreLibraryError(Exception):
    """The account can't be linked or synced; the message says why."""

    def __init__(self, message: str, *, needs_sign_in: bool = False) -> None:
        super().__init__(message)
        # The store refused the saved sign-in, so only the user can fix it.
        self.needs_sign_in = needs_sign_in


async def notify_sign_in_needed(
    user_id: int, storefront: RomStorefront, error: StoreLibraryError
) -> None:
    """Tell the user their store sign-in stopped working, so syncs resume."""
    # Imported here: the notification handler pulls in the socket server.
    from handler.notification_handler import notify
    from models.notification import NotificationKind, NotificationLevel

    await notify(
        user_id,
        NotificationKind.STOREFRONT_SIGN_IN_NEEDED,
        NotificationLevel.WARNING,
        {"storefront": storefront.value, "user_id": user_id, "error": str(error)},
    )


def text_app_id(store_id: str) -> int:
    """A stable 63-bit number standing in for a store's text id as an entry's app id."""
    digest = hashlib.blake2b(store_id.encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") & ((1 << 63) - 1)


def game_name_key(name: str) -> str:
    """A name reduced to letters and digits, so two stores' spellings meet."""
    folded = unicodedata.normalize("NFKD", _TRADEMARKS_RE.sub("", name))
    ascii_name = folded.encode("ascii", "ignore").decode().casefold()
    return _NON_ALNUM_RE.sub("", ascii_name)


def match_by_name[K](
    titles: Mapping[K, str], roms: Sequence[tuple[int, str | None, str]]
) -> dict[K, int]:
    """Each title's rom with the same name, preferring one with a file."""
    by_key: dict[str, int] = {}
    for rom_id, name, fs_name in roms:
        key = game_name_key(name or fs_rom_handler.get_file_name_with_no_tags(fs_name))
        if key:
            by_key.setdefault(key, rom_id)
    matched: dict[K, int] = {}
    for item, title in titles.items():
        match = by_key.get(game_name_key(title))
        if match is not None:
            matched[item] = match
    return matched


def store_only_rom(
    platform: Platform,
    storefront: RomStorefront,
    *,
    title: str,
    store_tag: str,
    cover_url: str,
) -> Rom:
    """A rom for a game the user owns only in a store, with no file behind it.

    Args:
        store_tag: Kept in the folder name so two games sharing a title stay apart.
    """
    fs_name = sanitize_filename(f"{title} ({store_tag})")
    return Rom(
        platform_id=platform.id,
        fs_name=fs_name,
        tags=fs_rom_handler.parse_tags(fs_name).other_tags,
        fs_path=build_physical_fs_path(platform, subdir=f".{storefront.value}"),
        fs_size_bytes=0,
        name=title,
        storefront=storefront,
        url_cover=cover_url,
        url_manual="",
        url_screenshots=[],
    )


def refresh_collections(rom_ids: Sequence[int], store: str) -> None:
    if not rom_ids:
        return
    try:
        db_collection_handler.refresh_smart_collections_for_roms(list(rom_ids))
    except Exception as e:
        # The roms are committed, so a stale count is the worst this costs.
        log.error(f"Couldn't refresh smart collections for {store} roms: {e}")
