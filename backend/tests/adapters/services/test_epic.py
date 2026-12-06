import pytest

from adapters.services.epic import (
    EPIC_CLIENT_ID,
    EPIC_LOGIN_URL,
    EpicLibraryItem,
    EpicTokens,
    _tokens_from,
    catalog_item_from,
    epic_code_from,
    tokens_need_refresh,
)

CODE = "0123456789abcdef0123456789abcdef"


def test_the_login_url_redirects_to_a_code_page():
    assert EPIC_LOGIN_URL.startswith("https://www.epicgames.com/id/login?redirectUrl=")
    assert EPIC_CLIENT_ID in EPIC_LOGIN_URL


@pytest.mark.parametrize(
    ("pasted", "code"),
    [
        (f'{{"redirectUrl":"x","authorizationCode":"{CODE}","sid":null}}', CODE),
        (f"  {CODE}  ", CODE),
        (f'"authorizationCode":"{CODE}"', CODE),
        ('{"authorizationCode":null}', None),
        ("", None),
    ],
)
def test_reads_the_code_from_what_was_pasted(pasted: str, code: str | None):
    assert epic_code_from(pasted) == code


def test_reads_the_token_answer():
    tokens = _tokens_from(
        {
            "access_token": "a",
            "refresh_token": "r",
            "account_id": "acc",
            "displayName": "lelis",
            "expires_at": "1970-01-01T00:16:40.000Z",
        },
        now=0,
    )

    assert tokens["display_name"] == "lelis"
    assert tokens["expires_at"] == 1000.0
    assert not tokens_need_refresh(tokens, 800.0)
    assert tokens_need_refresh(tokens, 900.0)


def test_a_token_without_expiry_lasts_its_lifetime():
    tokens: EpicTokens = _tokens_from(
        {"access_token": "a", "refresh_token": "r", "account_id": "acc"}, now=10
    )

    assert tokens["expires_at"] == 3610


def test_reads_a_game_from_the_catalog():
    item = catalog_item_from(
        {
            "title": "Control",
            "categories": [{"path": "games"}, {"path": "applications"}],
            "keyImages": [
                {"type": "Thumbnail", "url": "thumb"},
                {"type": "DieselGameBoxTall", "url": "tall"},
            ],
            "customAttributes": {
                "com.epicgames.app.productSlug": {"value": "control/home"}
            },
        }
    )

    assert item.title == "Control"
    assert item.is_game
    assert item.cover_url == "tall"
    assert item.slug == "control/home"


def test_dlc_is_not_a_game():
    item = catalog_item_from(
        {
            "title": "Control: The Foundation",
            "categories": [{"path": "games"}],
            "mainGameItem": {"id": "x"},
        }
    )

    assert not item.is_game
    assert item.slug is None


def test_digital_extras_are_not_a_game():
    item = catalog_item_from(
        {
            "title": "Death Stranding Content",
            "categories": [{"path": "digitalextras"}, {"path": "games"}],
        }
    )

    assert not item.is_game


def test_the_launch_ref_joins_the_three_ids():
    assert EpicLibraryItem("ns", "cat", "App").launch_ref == "ns:cat:App"
