from datetime import datetime, timezone

import pytest

from adapters.services.xbox import (
    XBOX_CLIENT_ID,
    title_from,
    xbox_code_from,
    xbox_login_url,
)


def test_the_login_url_asks_for_a_code_on_the_desktop_page():
    url = xbox_login_url()

    assert url.startswith("https://login.live.com/oauth20_authorize.srf?")
    assert f"client_id={XBOX_CLIENT_ID}" in url
    assert "oauth20_desktop.srf" in url


@pytest.mark.parametrize(
    ("pasted", "code"),
    [
        (
            "https://login.live.com/oauth20_desktop.srf?code=M.C5_BAY.2&lc=1046",
            "M.C5_BAY.2",
        ),
        ("  M.C5_BAY.2  ", "M.C5_BAY.2"),
        ("https://login.live.com/oauth20_desktop.srf?lc=1046", None),
        ("", None),
    ],
)
def test_reads_the_code_from_the_pasted_address(pasted: str, code: str | None):
    assert xbox_code_from(pasted) == code


def test_reads_a_pc_game_from_the_history():
    title = title_from(
        {
            "titleId": "1659804324",
            "name": "Forza Horizon 5",
            "type": "Game",
            "devices": ["XboxSeries", "PC"],
            "pfn": "Microsoft.624F8B84B80_8wekyb3d8bbwe",
            "displayImage": "tile",
            "images": [{"type": "Poster", "url": "poster"}],
            "titleHistory": {"lastTimePlayed": "2024-03-01T10:00:00.000Z"},
        }
    )

    assert title is not None
    assert (title.title_id, title.name, title.cover_url) == (
        1659804324,
        "Forza Horizon 5",
        "poster",
    )
    assert title.pfn == "Microsoft.624F8B84B80_8wekyb3d8bbwe"
    assert title.last_played_at == datetime(2024, 3, 1, 10, tzinfo=timezone.utc)


def test_falls_back_to_the_tile_without_portrait_art():
    title = title_from(
        {
            "titleId": "1",
            "name": "A",
            "type": "Game",
            "devices": ["Win32"],
            "displayImage": "tile",
        }
    )

    assert title is not None
    assert title.cover_url == "tile"
    assert title.last_played_at is None


@pytest.mark.parametrize(
    "body",
    [
        {
            "titleId": "1",
            "name": "Console only",
            "type": "Game",
            "devices": ["XboxOne"],
        },
        {"titleId": "2", "name": "Netflix", "type": "App", "devices": ["PC"]},
        {"name": "No id", "type": "Game", "devices": ["PC"]},
    ],
)
def test_skips_what_is_not_a_pc_game(body: dict):
    assert title_from(body) is None
