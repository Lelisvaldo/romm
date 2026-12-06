from unittest.mock import AsyncMock, patch

from handler.store_library import StoreLibraryError, notify_sign_in_needed
from models.notification import NotificationKind, NotificationLevel
from models.rom import RomStorefront


def test_an_error_needs_no_sign_in_unless_told():
    assert StoreLibraryError("down").needs_sign_in is False
    assert StoreLibraryError("refused", needs_sign_in=True).needs_sign_in is True


async def test_notify_sign_in_needed_warns_the_user():
    with patch("handler.notification_handler.notify", new_callable=AsyncMock) as notify:
        await notify_sign_in_needed(
            7, RomStorefront.EPIC, StoreLibraryError("Token expired")
        )

    notify.assert_awaited_once_with(
        7,
        NotificationKind.STOREFRONT_SIGN_IN_NEEDED,
        NotificationLevel.WARNING,
        {"storefront": "epic", "user_id": 7, "error": "Token expired"},
    )
