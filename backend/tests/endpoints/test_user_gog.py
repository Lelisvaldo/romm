from unittest.mock import AsyncMock, patch

from fastapi import status
from fastapi.testclient import TestClient
from tests.factories import STEAM_ID

from handler.database import db_storefront_library_handler, db_user_handler
from handler.gog_library_handler import GOG, GogLibraryError
from models.user import User


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_no_gog_account_is_linked_at_first(
    client: TestClient, access_token: str, admin_user: User
):
    response = client.get(
        f"/api/users/{admin_user.id}/gog", headers=_auth(access_token)
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json() is None


def test_login_points_at_gog(client: TestClient, access_token: str, admin_user: User):
    response = client.get(
        f"/api/users/{admin_user.id}/gog/login", headers=_auth(access_token)
    )

    assert response.json()["url"].startswith("https://auth.gog.com/auth?")


def test_a_refused_link_is_a_bad_request(
    client: TestClient, access_token: str, admin_user: User
):
    with patch(
        "endpoints.user.link_gog_account",
        AsyncMock(side_effect=GogLibraryError("GOG refused the sign-in")),
    ):
        response = client.post(
            f"/api/users/{admin_user.id}/gog",
            headers=_auth(access_token),
            json={"address": "nope"},
        )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()["detail"] == "GOG refused the sign-in"


def test_syncing_without_an_account_is_a_bad_request(
    client: TestClient, access_token: str, admin_user: User
):
    response = client.post(
        f"/api/users/{admin_user.id}/gog/sync", headers=_auth(access_token)
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_lists_each_linked_store_account(
    client: TestClient, access_token: str, admin_user: User
):
    db_user_handler.update_user(
        admin_user.id, {"steam_id": STEAM_ID, "steam_persona_name": "Gabe"}
    )
    db_storefront_library_handler.save_account(
        admin_user.id, GOG, account_id="9", username="gogger", sealed_tokens="x"
    )

    response = client.get(
        f"/api/users/{admin_user.id}/storefronts", headers=_auth(access_token)
    )

    assert response.status_code == status.HTTP_200_OK
    assert [(a["storefront"], a["username"]) for a in response.json()] == [
        ("steam", "Gabe"),
        ("gog", "gogger"),
    ]
    assert response.json()[0]["last_synced_at"] is None


def test_linking_starts_the_first_sync(
    client: TestClient, access_token: str, admin_user: User
):
    async def link(user: User, address: str) -> None:
        db_storefront_library_handler.save_account(
            user.id, GOG, account_id="9", username="gogger", sealed_tokens="x"
        )

    with (
        patch("endpoints.user.link_gog_account", link),
        patch("endpoints.user.has_live_worker", return_value=True),
        patch("endpoints.user.enqueue_task") as enqueue,
    ):
        response = client.post(
            f"/api/users/{admin_user.id}/gog",
            headers=_auth(access_token),
            json={"address": "x"},
        )

    assert response.status_code == status.HTTP_200_OK
    assert enqueue.call_args.args[0] == "sync_gog_libraries"
