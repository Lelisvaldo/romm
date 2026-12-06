from typing import Any

from endpoints.sockets.scan import ScanPayload, queue_scan
from exceptions.socket_exceptions import NoScanWorkerException
from handler.database import db_storefront_library_handler, db_user_handler
from handler.scan.sources import ScanType
from handler.store_library import notify_sign_in_needed
from handler.ubisoft_library_handler import (
    UBISOFT,
    UbisoftLibraryError,
    sync_ubisoft_library,
)
from logger.logger import log
from models.rom import RomStorefront
from tasks.registry import SYNC_UBISOFT_LIBRARIES_SPEC
from tasks.tasks import PeriodicTask
from utils.context import initialize_context

from . import UpdateStats


async def _scan_new_roms(rom_ids: list[int], user_id: int | None) -> None:
    try:
        await queue_scan(
            ScanPayload(type=ScanType.UNMATCHED, roms_ids=rom_ids),
            started_by_user_id=user_id,
        )
    except NoScanWorkerException:
        log.warning(
            f"No scan worker is running, so {len(rom_ids)} Ubisoft games wait "
            "for a cover until a scan runs"
        )


class SyncUbisoftLibrariesTask(PeriodicTask):
    def __init__(self) -> None:
        super().__init__(SYNC_UBISOFT_LIBRARIES_SPEC)

    @initialize_context()
    async def run(self, user_id: int | None = None) -> dict[str, Any]:
        """Sync one user's Ubisoft library, or every linked user's.

        Raises:
            UbisoftLibraryError: The one user asked for can't be synced.
        """
        update_stats = UpdateStats()
        if user_id is None:
            user_ids = [
                account.user_id
                for account in db_storefront_library_handler.get_accounts(UBISOFT)
            ]
        else:
            user_ids = [user_id]
        update_stats.update(processed=0, total=len(user_ids))

        new_rom_ids: list[int] = []
        for processed, current_id in enumerate(user_ids, start=1):
            user = db_user_handler.get_user(current_id)
            if user is None:
                continue
            try:
                result = await sync_ubisoft_library(user)
            except UbisoftLibraryError as e:
                if user_id is not None:
                    raise
                log.error(f"Ubisoft library sync failed for {user.username}: {e}")
                if e.needs_sign_in:
                    await notify_sign_in_needed(user.id, RomStorefront.UBISOFT, e)
            else:
                log.info(
                    f"Synced {user.username}'s Ubisoft library: {result.owned} "
                    f"owned, {result.linked} already in the library, "
                    f"{result.created} added, {result.removed} no longer owned"
                )
                new_rom_ids.extend(result.new_rom_ids)
            update_stats.update(processed=processed)

        if new_rom_ids:
            await _scan_new_roms(sorted(set(new_rom_ids)), user_id)
        return update_stats.to_dict()


sync_ubisoft_libraries_task = SyncUbisoftLibrariesTask()
