from typing import Any

from endpoints.sockets.scan import ScanPayload, queue_scan
from exceptions.socket_exceptions import NoScanWorkerException
from handler.database import db_storefront_library_handler, db_user_handler
from handler.gog_library_handler import GOG, GogLibraryError, sync_gog_library
from handler.scan.sources import ScanType
from handler.store_library import notify_sign_in_needed
from logger.logger import log
from models.rom import RomStorefront
from tasks.registry import SYNC_GOG_LIBRARIES_SPEC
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
            f"No scan worker is running, so {len(rom_ids)} GOG games keep only "
            "GOG's cover until a scan runs"
        )


class SyncGogLibrariesTask(PeriodicTask):
    def __init__(self) -> None:
        super().__init__(SYNC_GOG_LIBRARIES_SPEC)

    @initialize_context()
    async def run(self, user_id: int | None = None) -> dict[str, Any]:
        """Sync one user's GOG library, or every linked user's.

        Raises:
            GogLibraryError: The one user asked for can't be synced.
        """
        update_stats = UpdateStats()
        if user_id is None:
            user_ids = [
                account.user_id
                for account in db_storefront_library_handler.get_accounts(GOG)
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
                result = await sync_gog_library(user)
            except GogLibraryError as e:
                if user_id is not None:
                    raise
                log.error(f"GOG library sync failed for {user.username}: {e}")
                if e.needs_sign_in:
                    await notify_sign_in_needed(user.id, RomStorefront.GOG, e)
            else:
                log.info(
                    f"Synced {user.username}'s GOG library: {result.owned} owned, "
                    f"{result.linked} already in the library, {result.created} "
                    f"added, {result.removed} no longer owned, {result.skipped} "
                    "not games"
                )
                new_rom_ids.extend(result.new_rom_ids)
            update_stats.update(processed=processed)

        if new_rom_ids:
            await _scan_new_roms(sorted(set(new_rom_ids)), user_id)
        return update_stats.to_dict()


sync_gog_libraries_task = SyncGogLibrariesTask()
