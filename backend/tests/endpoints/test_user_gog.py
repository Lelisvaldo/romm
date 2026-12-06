from unittest.mock import AsyncMock, patch

from fastapi import status
from fastapi.testclient import TestClient

from handler.gog_library_handler import GogLibraryError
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
