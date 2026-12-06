from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from handler.epic_library_handler import EpicLibraryError
from handler.gog_library_handler import GogLibraryError
from handler.xbox_library_handler import XboxLibraryError
from models.rom import RomStorefront
from models.user import User
from tasks.scheduled.sync_epic_libraries import SyncEpicLibrariesTask
from tasks.scheduled.sync_gog_libraries import SyncGogLibrariesTask
from tasks.scheduled.sync_xbox_libraries import SyncXboxLibrariesTask

STORES = [
    pytest.param(
        SyncGogLibrariesTask, "sync_gog", GogLibraryError, RomStorefront.GOG, id="gog"
    ),
    pytest.param(
        SyncEpicLibrariesTask,
        "sync_epic",
        EpicLibraryError,
        RomStorefront.EPIC,
        id="epic",
    ),
    pytest.param(
        SyncXboxLibrariesTask,
        "sync_xbox",
        XboxLibraryError,
        RomStorefront.XBOX,
        id="xbox",
    ),
]


@pytest.mark.parametrize(("task_cls", "store", "error_cls", "storefront"), STORES)
@pytest.mark.parametrize("needs_sign_in", [True, False])
async def test_a_refused_sign_in_tells_the_user(
    admin_user: User, task_cls, store, error_cls, storefront, needs_sign_in
):
    module = f"tasks.scheduled.{store}_libraries"
    error = error_cls("refused", needs_sign_in=needs_sign_in)
    with (
        patch(
            f"{module}.db_storefront_library_handler.get_accounts",
            return_value=[SimpleNamespace(user_id=admin_user.id)],
        ),
        patch(f"{module}.{store}_library", new_callable=AsyncMock, side_effect=error),
        patch(f"{module}.notify_sign_in_needed", new_callable=AsyncMock) as notify,
    ):
        await task_cls().run()

    if needs_sign_in:
        notify.assert_awaited_once_with(admin_user.id, storefront, error)
    else:
        notify.assert_not_awaited()
