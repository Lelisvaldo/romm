from fastapi import status
from fastapi.testclient import TestClient
from tests.factories import make_platform, make_rom, make_steam_library_entry

from models.user import User


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_lists_the_stores_that_own_games(
    client: TestClient, access_token: str, admin_user: User
):
    rom = make_rom(make_platform("win"), "Half-Life 2", steam_id=220)
    make_steam_library_entry(admin_user, rom)

    response = client.get(
        f"/api/users/{admin_user.id}/storefronts/showcase",
        headers=_auth(access_token),
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == [{"storefront": "steam", "rom_count": 1, "covers": []}]


def test_nothing_owned_is_an_empty_list(
    client: TestClient, access_token: str, admin_user: User
):
    response = client.get(
        f"/api/users/{admin_user.id}/storefronts/showcase",
        headers=_auth(access_token),
    )

    assert response.json() == []
