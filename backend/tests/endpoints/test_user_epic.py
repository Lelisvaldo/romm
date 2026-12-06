from unittest.mock import AsyncMock, patch

from fastapi import status
from fastapi.testclient import TestClient

from handler.database import db_storefront_library_handler
from handler.epic_library_handler import EPIC, EpicLibraryError
from models.user import User


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_no_epic_account_is_linked_at_first(
    client: TestClient, access_token: str, admin_user: User
):
    response = client.get(
        f"/api/users/{admin_user.id}/epic", headers=_auth(access_token)
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json() is None


def test_login_points_at_epic(client: TestClient, access_token: str, admin_user: User):
    response = client.get(
        f"/api/users/{admin_user.id}/epic/login", headers=_auth(access_token)
    )

    assert response.json()["url"].startswith("https://www.epicgames.com/id/login")


def test_a_refused_link_is_a_bad_request(
    client: TestClient, access_token: str, admin_user: User
):
    with patch(
        "endpoints.user.link_epic_account",
        AsyncMock(side_effect=EpicLibraryError("Epic refused the sign-in")),
    ):
        response = client.post(
            f"/api/users/{admin_user.id}/epic",
            headers=_auth(access_token),
            json={"code": "nope"},
        )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "Epic refused the sign-in"


def test_syncing_without_an_account_is_a_bad_request(
    client: TestClient, access_token: str, admin_user: User
):
    response = client.post(
        f"/api/users/{admin_user.id}/epic/sync", headers=_auth(access_token)
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_a_linked_account_is_listed_and_unlinked(
    client: TestClient, access_token: str, admin_user: User
):
    db_storefront_library_handler.save_account(
        admin_user.id, EPIC, account_id="9", username="epicer", sealed_tokens="x"
    )

    listed = client.get(
        f"/api/users/{admin_user.id}/storefronts", headers=_auth(access_token)
    )
    deleted = client.delete(
        f"/api/users/{admin_user.id}/epic", headers=_auth(access_token)
    )

    assert [(a["storefront"], a["username"]) for a in listed.json()] == [
        ("epic", "epicer")
    ]
    assert deleted.status_code == status.HTTP_204_NO_CONTENT
    assert db_storefront_library_handler.get_account(admin_user.id, EPIC) is None


def test_linking_starts_the_first_sync(
    client: TestClient, access_token: str, admin_user: User
):
    async def link(user: User, code: str) -> None:
        db_storefront_library_handler.save_account(
            user.id, EPIC, account_id="9", username="epicer", sealed_tokens="x"
        )

    with (
        patch("endpoints.user.link_epic_account", link),
        patch("endpoints.user.has_live_worker", return_value=True),
        patch("endpoints.user.enqueue_task") as enqueue,
    ):
        response = client.post(
            f"/api/users/{admin_user.id}/epic",
            headers=_auth(access_token),
            json={"code": "abc"},
        )

    assert response.status_code == status.HTTP_200_OK
    enqueue.assert_called_once()
    assert enqueue.call_args.args[0] == "sync_epic_libraries"
    assert enqueue.call_args.kwargs["task_kwargs"] == {"user_id": admin_user.id}


def test_linking_without_a_worker_still_links(
    client: TestClient, access_token: str, admin_user: User
):
    async def link(user: User, code: str) -> None:
        db_storefront_library_handler.save_account(
            user.id, EPIC, account_id="9", username="epicer", sealed_tokens="x"
        )

    with (
        patch("endpoints.user.link_epic_account", link),
        patch("endpoints.user.has_live_worker", return_value=False),
        patch("endpoints.user.enqueue_task") as enqueue,
    ):
        response = client.post(
            f"/api/users/{admin_user.id}/epic",
            headers=_auth(access_token),
            json={"code": "abc"},
        )

    assert response.status_code == status.HTTP_200_OK
    enqueue.assert_not_called()
