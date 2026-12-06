from unittest.mock import AsyncMock, patch

from fastapi import status
from fastapi.testclient import TestClient

from handler.battlenet_library_handler import BATTLENET, BattlenetLibraryError
from handler.database import db_storefront_library_handler
from models.user import User


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_no_battlenet_account_is_linked_at_first(
    client: TestClient, access_token: str, admin_user: User
):
    response = client.get(
        f"/api/users/{admin_user.id}/battlenet", headers=_auth(access_token)
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json() is None


def test_a_refused_link_is_a_bad_request(
    client: TestClient, access_token: str, admin_user: User
):
    with patch(
        "endpoints.user.link_battlenet_account",
        AsyncMock(side_effect=BattlenetLibraryError("Battle.net refused the login")),
    ):
        response = client.post(
            f"/api/users/{admin_user.id}/battlenet",
            headers=_auth(access_token),
            json={"pasted": "nope"},
        )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "Battle.net refused the login"


def test_syncing_without_an_account_is_a_bad_request(
    client: TestClient, access_token: str, admin_user: User
):
    response = client.post(
        f"/api/users/{admin_user.id}/battlenet/sync", headers=_auth(access_token)
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_a_linked_account_is_listed_and_unlinked(
    client: TestClient, access_token: str, admin_user: User
):
    db_storefront_library_handler.save_account(
        admin_user.id, BATTLENET, account_id="9", username="blizzfan", sealed_tokens="x"
    )

    listed = client.get(
        f"/api/users/{admin_user.id}/storefronts", headers=_auth(access_token)
    )
    deleted = client.delete(
        f"/api/users/{admin_user.id}/battlenet", headers=_auth(access_token)
    )

    assert [(a["storefront"], a["username"]) for a in listed.json()] == [
        ("battlenet", "blizzfan")
    ]
    assert deleted.status_code == status.HTTP_204_NO_CONTENT
    assert db_storefront_library_handler.get_account(admin_user.id, BATTLENET) is None


def test_linking_starts_the_first_sync(
    client: TestClient, access_token: str, admin_user: User
):
    async def link(user: User, code: str) -> None:
        db_storefront_library_handler.save_account(
            user.id, BATTLENET, account_id="9", username="blizzfan", sealed_tokens="x"
        )

    with (
        patch("endpoints.user.link_battlenet_account", link),
        patch("endpoints.user.has_live_worker", return_value=True),
        patch("endpoints.user.enqueue_task") as enqueue,
    ):
        response = client.post(
            f"/api/users/{admin_user.id}/battlenet",
            headers=_auth(access_token),
            json={"pasted": "abc"},
        )

    assert response.status_code == status.HTTP_200_OK
    enqueue.assert_called_once()
    assert enqueue.call_args.args[0] == "sync_battlenet_libraries"
    assert enqueue.call_args.kwargs["task_kwargs"] == {"user_id": admin_user.id}


def test_linking_without_a_worker_still_links(
    client: TestClient, access_token: str, admin_user: User
):
    async def link(user: User, code: str) -> None:
        db_storefront_library_handler.save_account(
            user.id, BATTLENET, account_id="9", username="blizzfan", sealed_tokens="x"
        )

    with (
        patch("endpoints.user.link_battlenet_account", link),
        patch("endpoints.user.has_live_worker", return_value=False),
        patch("endpoints.user.enqueue_task") as enqueue,
    ):
        response = client.post(
            f"/api/users/{admin_user.id}/battlenet",
            headers=_auth(access_token),
            json={"pasted": "abc"},
        )

    assert response.status_code == status.HTTP_200_OK
    enqueue.assert_not_called()
