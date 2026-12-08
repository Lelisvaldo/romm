from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, datetime
from itertools import batched
from typing import NamedTuple

from sqlalchemy import delete, desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, load_only

from decorators.database import INJECTED_SESSION, begin_session
from handler.filesystem import fs_rom_handler
from logger.logger import log
from models.rom import Rom, RomStorefront
from models.steam_library import SteamLibraryEntry
from models.storefront_account import StorefrontAccount, StorefrontLibraryEntry

from .base_handler import DBBaseHandler

# The showcase entry for the user's VR games, across every store.
VR_SHOWCASE = "vr"

# Keeps each IN list well under every database's bound-parameter limit.
APP_ID_CHUNK_SIZE = 1000


def _as_utc(value: datetime | None) -> datetime | None:
    """`value` as UTC-aware, since MariaDB reads timezone-aware columns back naive."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=UTC)


class LibraryChanges(NamedTuple):
    added: list[int]
    removed: list[int]


class StoreShowcase(NamedTuple):
    storefront: str
    rom_count: int
    covers: list[str]


class DBStorefrontLibraryHandler(DBBaseHandler):
    @begin_session
    def get_account(
        self, user_id: int, storefront: str, session: Session = INJECTED_SESSION
    ) -> StorefrontAccount | None:
        return session.scalar(
            select(StorefrontAccount).where(
                StorefrontAccount.user_id == user_id,
                StorefrontAccount.storefront == storefront,
            )
        )

    @begin_session
    def get_accounts(
        self, storefront: str, session: Session = INJECTED_SESSION
    ) -> Sequence[StorefrontAccount]:
        return session.scalars(
            select(StorefrontAccount).where(StorefrontAccount.storefront == storefront)
        ).all()

    @begin_session
    def get_user_accounts(
        self, user_id: int, session: Session = INJECTED_SESSION
    ) -> Sequence[StorefrontAccount]:
        return session.scalars(
            select(StorefrontAccount)
            .where(StorefrontAccount.user_id == user_id)
            .order_by(StorefrontAccount.storefront)
        ).all()

    @begin_session
    def save_account(
        self,
        user_id: int,
        storefront: str,
        *,
        account_id: str,
        username: str,
        sealed_tokens: str,
        session: Session = INJECTED_SESSION,
    ) -> StorefrontAccount:
        """Link the account, replacing the user's library when it is another one."""
        account = session.scalar(
            select(StorefrontAccount)
            .where(
                StorefrontAccount.user_id == user_id,
                StorefrontAccount.storefront == storefront,
            )
            .with_for_update()
        )
        if account is not None and account.account_id != account_id:
            session.execute(
                delete(StorefrontLibraryEntry).where(
                    StorefrontLibraryEntry.user_id == user_id,
                    StorefrontLibraryEntry.storefront == storefront,
                )
            )
        if account is None:
            account = StorefrontAccount(user_id=user_id, storefront=storefront)
            session.add(account)
        account.account_id = account_id
        account.username = username
        account.sealed_tokens = sealed_tokens
        session.flush()
        return account

    @begin_session
    def update_tokens(
        self,
        account_id: int,
        sealed_tokens: str,
        session: Session = INJECTED_SESSION,
    ) -> None:
        account = session.get(StorefrontAccount, account_id)
        if account is not None:
            account.sealed_tokens = sealed_tokens

    @begin_session
    def delete_account(
        self, user_id: int, storefront: str, session: Session = INJECTED_SESSION
    ) -> list[int]:
        """Unlink the account and forget its games.

        Returns:
            The ids of the roms its games pointed at.
        """
        rom_ids = list(
            session.scalars(
                select(StorefrontLibraryEntry.rom_id).where(
                    StorefrontLibraryEntry.user_id == user_id,
                    StorefrontLibraryEntry.storefront == storefront,
                )
            ).all()
        )
        session.execute(
            delete(StorefrontLibraryEntry).where(
                StorefrontLibraryEntry.user_id == user_id,
                StorefrontLibraryEntry.storefront == storefront,
            )
        )
        session.execute(
            delete(StorefrontAccount).where(
                StorefrontAccount.user_id == user_id,
                StorefrontAccount.storefront == storefront,
            )
        )
        return rom_ids

    @begin_session
    def get_rom_ids_by_app_id(
        self,
        storefront: str,
        app_ids: Sequence[int],
        session: Session = INJECTED_SESSION,
    ) -> dict[int, int]:
        """The rom any user's entry already ties each app to."""
        rom_ids: dict[int, int] = {}
        for chunk in batched(app_ids, APP_ID_CHUNK_SIZE, strict=False):
            for app_id, rom_id in session.execute(
                select(StorefrontLibraryEntry.app_id, StorefrontLibraryEntry.rom_id)
                .where(
                    StorefrontLibraryEntry.storefront == storefront,
                    StorefrontLibraryEntry.app_id.in_(chunk),
                )
                .order_by(StorefrontLibraryEntry.id)
            ).all():
                rom_ids.setdefault(app_id, rom_id)
        return rom_ids

    @begin_session
    def get_platform_roms_by_name(
        self, platform_id: int, session: Session = INJECTED_SESSION
    ) -> Sequence[tuple[int, str | None, str]]:
        """Every rom on the platform as (id, name, fs_name), files first."""
        return [
            (row.id, row.name, row.fs_name)
            for row in session.execute(
                select(Rom.id, Rom.name, Rom.fs_name)
                .where(Rom.platform_id == platform_id)
                .order_by(Rom.storefront.is_not(None), Rom.id)
            ).all()
        ]

    @begin_session
    def add_store_only_roms(
        self, roms: Mapping[int, Rom], session: Session = INJECTED_SESSION
    ) -> dict[int, int]:
        """Insert each app's store-only rom, reusing the row already at its path.

        Roms whose folder name the config excludes are skipped.

        Returns:
            Each app's rom id.
        """
        rom_ids: dict[int, int] = {}
        for app_id, rom in roms.items():
            if not fs_rom_handler.exclude_multi_roms([rom.fs_name]):
                continue
            try:
                with session.begin_nested():
                    session.add(rom)
                    session.flush()
            except IntegrityError:
                existing_id = session.scalar(
                    select(Rom.id).where(
                        Rom.platform_id == rom.platform_id,
                        Rom.full_path_hash == rom.full_path_hash,
                    )
                )
                if existing_id is None:
                    log.warning(f"Skipping store app {app_id}: its rom can't be added")
                    continue
                rom_ids[app_id] = existing_id
                continue
            rom_ids[app_id] = rom.id
        return rom_ids

    @begin_session
    def replace_entries(
        self,
        user_id: int,
        storefront: str,
        entries: Sequence[StorefrontLibraryEntry],
        session: Session = INJECTED_SESSION,
    ) -> LibraryChanges:
        """Make `entries` the user's whole library on `storefront`."""
        existing = {
            entry.app_id: entry
            for entry in session.scalars(
                select(StorefrontLibraryEntry).where(
                    StorefrontLibraryEntry.user_id == user_id,
                    StorefrontLibraryEntry.storefront == storefront,
                )
            ).all()
        }
        owned = {entry.app_id for entry in entries}
        dropped = [app_id for app_id in existing if app_id not in owned]
        for chunk in batched(dropped, APP_ID_CHUNK_SIZE, strict=False):
            session.execute(
                delete(StorefrontLibraryEntry).where(
                    StorefrontLibraryEntry.user_id == user_id,
                    StorefrontLibraryEntry.storefront == storefront,
                    StorefrontLibraryEntry.app_id.in_(chunk),
                )
            )

        added: list[int] = []
        for entry in entries:
            current = existing.get(entry.app_id)
            if current is None:
                entry.user_id = user_id
                entry.storefront = storefront
                session.add(entry)
                added.append(entry.app_id)
                continue
            if current.rom_id != entry.rom_id:
                current.rom_id = entry.rom_id
            # A sync only reads the catalog for new games, so it has no slug for the rest.
            if entry.slug is not None and current.slug != entry.slug:
                current.slug = entry.slug
            if entry.launch_ref is not None and current.launch_ref != entry.launch_ref:
                current.launch_ref = entry.launch_ref
            if current.playtime_minutes != entry.playtime_minutes:
                current.playtime_minutes = entry.playtime_minutes
            if _as_utc(current.last_played_at) != _as_utc(entry.last_played_at):
                current.last_played_at = entry.last_played_at
        return LibraryChanges(added=added, removed=dropped)

    @begin_session
    def mark_synced(
        self, account_id: int, when: datetime, session: Session = INJECTED_SESSION
    ) -> None:
        account = session.get(StorefrontAccount, account_id)
        if account is not None:
            account.last_synced_at = when

    @begin_session
    def get_rom_entries(
        self, user_id: int, rom_id: int, session: Session = INJECTED_SESSION
    ) -> Sequence[StorefrontLibraryEntry]:
        return session.scalars(
            select(StorefrontLibraryEntry)
            .where(
                StorefrontLibraryEntry.user_id == user_id,
                StorefrontLibraryEntry.rom_id == rom_id,
            )
            .order_by(StorefrontLibraryEntry.storefront)
        ).all()

    @begin_session
    def get_entries_for_roms(
        self,
        user_id: int,
        rom_ids: Collection[int],
        session: Session = INJECTED_SESSION,
    ) -> dict[int, list[StorefrontLibraryEntry]]:
        """The user's entries for each of `rom_ids`, by rom id."""
        entries: dict[int, list[StorefrontLibraryEntry]] = {}
        for chunk in batched(rom_ids, APP_ID_CHUNK_SIZE, strict=False):
            for entry in session.scalars(
                select(StorefrontLibraryEntry)
                .where(
                    StorefrontLibraryEntry.user_id == user_id,
                    StorefrontLibraryEntry.rom_id.in_(chunk),
                )
                .order_by(StorefrontLibraryEntry.storefront)
            ).all():
                entries.setdefault(entry.rom_id, []).append(entry)
        return entries

    @begin_session
    def get_owned_app_ids(
        self, user_id: int, storefront: str, session: Session = INJECTED_SESSION
    ) -> list[int]:
        return list(
            session.scalars(
                select(StorefrontLibraryEntry.app_id)
                .where(
                    StorefrontLibraryEntry.user_id == user_id,
                    StorefrontLibraryEntry.storefront == storefront,
                )
                .order_by(StorefrontLibraryEntry.app_id)
            ).all()
        )

    @begin_session
    def get_showcases(
        self,
        user_id: int,
        covers_per_store: int,
        vr_tag: str,
        session: Session = INJECTED_SESSION,
    ) -> list[StoreShowcase]:
        """Each store's owned rom count and most played covers, biggest store first,
        plus a `VR_SHOWCASE` entry for the owned roms tagged `vr_tag`.

        A rom owned on several stores lends its cover to one entry only: VR picks
        first, then the smaller stores, so none runs out.
        """
        owned: dict[str, list[Rom]] = {}
        for storefront in RomStorefront:
            if storefront is RomStorefront.STEAM:
                # Matches the gallery's owned-on-Steam filter, which goes by app id.
                stmt = (
                    select(Rom)
                    .join(
                        SteamLibraryEntry,
                        SteamLibraryEntry.steam_app_id == Rom.steam_id,
                    )
                    .where(SteamLibraryEntry.user_id == user_id)
                    .order_by(desc(SteamLibraryEntry.playtime_minutes), Rom.id)
                )
            else:
                stmt = (
                    select(Rom)
                    .join(
                        StorefrontLibraryEntry, StorefrontLibraryEntry.rom_id == Rom.id
                    )
                    .where(
                        StorefrontLibraryEntry.user_id == user_id,
                        StorefrontLibraryEntry.storefront == storefront.value,
                    )
                    .order_by(desc(StorefrontLibraryEntry.playtime_minutes), Rom.id)
                )
            roms = session.scalars(
                stmt.options(
                    load_only(Rom.id, Rom.path_cover_s, Rom.updated_at, Rom.tags)
                )
            ).all()
            unique = list({rom.id: rom for rom in roms}.values())
            if unique:
                owned[storefront.value] = unique

        vr = list(
            {
                rom.id: rom
                for roms in owned.values()
                for rom in roms
                if vr_tag in (rom.tags or [])
            }.values()
        )
        picking = sorted(owned.items(), key=lambda item: len(item[1]))
        if vr:
            picking.insert(0, (VR_SHOWCASE, vr))

        used: set[int] = set()
        covers: dict[str, list[str]] = {}
        for storefront, roms in picking:
            picked = covers[storefront] = []
            for rom in roms:
                if len(picked) == covers_per_store:
                    break
                if rom.id in used or not rom.path_cover_s:
                    continue
                used.add(rom.id)
                picked.append(rom.path_cover_small)

        showcases = sorted(
            (
                StoreShowcase(storefront, len(roms), covers[storefront])
                for storefront, roms in owned.items()
            ),
            key=lambda showcase: -showcase.rom_count,
        )
        if vr:
            showcases.append(StoreShowcase(VR_SHOWCASE, len(vr), covers[VR_SHOWCASE]))
        return showcases
