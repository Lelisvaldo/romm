from datetime import datetime, timezone

import pytest

from adapters.services.gog import (
    GOG_CLIENT_ID,
    GogGameStats,
    GogTokens,
    _stats_entry,
    gog_code_from,
    gog_login_url,
    release_from_gamesdb,
    tokens_need_refresh,
)


def test_the_login_url_asks_for_a_code_back_on_gog():
    url = gog_login_url()

    assert url.startswith("https://auth.gog.com/auth?")
    assert f"client_id={GOG_CLIENT_ID}" in url
    assert "response_type=code" in url


@pytest.mark.parametrize(
    ("pasted", "code"),
    [
        ("https://embed.gog.com/on_login_success?origin=client&code=AbC-1", "AbC-1"),
        ("  AbC-1  ", "AbC-1"),
        ("https://embed.gog.com/on_login_success?origin=client", None),
        ("", None),
    ],
)
def test_reads_the_code_from_the_pasted_address(pasted: str, code: str | None):
    assert gog_code_from(pasted) == code


def test_a_token_is_refreshed_shortly_before_it_expires():
    tokens = GogTokens(
        access_token="a", refresh_token="r", user_id="1", expires_at=1000.0
    )

    assert not tokens_need_refresh(tokens, 800.0)
    assert tokens_need_refresh(tokens, 900.0)


def test_reads_a_catalog_release():
    release = release_from_gamesdb(
        1207658924,
        {
            "type": "game",
            "title": {"*": "The Witcher: Enhanced Edition"},
            "game": {
                "visible_in_library": True,
                "slug": "the-witcher",
                "vertical_cover": {
                    "url_format": "https://images.gog.com/abc{formatter}.{ext}?x=1"
                },
                "summary": {"*": "An RPG."},
                "genres": [{"name": {"*": "Role-playing (RPG)"}}],
            },
        },
    )

    assert release.title == "The Witcher: Enhanced Edition"
    assert release.release_type == "game"
    assert release.cover_url == "https://images.gog.com/abc.jpg?x=1"
    assert release.slug == "the-witcher"
    assert release.genres == ["Role-playing (RPG)"]


def test_reads_a_games_playtime_and_last_session():
    stats = _stats_entry(
        {"48771": {"playtime": 95, "lastSession": "2024-03-01T20:00:00+00:00"}}
    )

    assert stats == GogGameStats(95, datetime(2024, 3, 1, 20, 0, tzinfo=timezone.utc))


def test_a_game_never_played_has_no_stats():
    assert _stats_entry([]) == GogGameStats(0, None)
