import json

import pytest

from adapters.services.battlenet import (
    BattlenetAPIError,
    BattlenetTitle,
    parse_pasted_list,
    titles_from,
)


def test_reads_known_and_unknown_titles_once_each():
    titles = titles_from(
        {
            "gameAccounts": [
                {"titleId": 5730135, "localizedGameName": "World of Warcraft®"},
                {"titleId": 5730135, "localizedGameName": "World of Warcraft®"},
                {"titleId": 99, "localizedGameName": " Some New Game "},
                {"titleId": "bad"},
                {"titleId": 100, "localizedGameName": ""},
            ]
        }
    )

    assert titles == [
        BattlenetTitle(5730135, "World of Warcraft", "WoW"),
        BattlenetTitle(99, "Some New Game", None),
    ]


def test_another_answer_is_not_a_game_list():
    with pytest.raises(BattlenetAPIError):
        titles_from({"classicGames": [{"cdKeys": ["XXXX"]}]})


def test_a_pasted_list_is_read_and_a_cookie_is_not():
    pasted = json.dumps({"gameAccounts": [{"titleId": 4613486}]})

    assert parse_pasted_list(pasted) == [BattlenetTitle(4613486, "Diablo IV", "Fen")]
    assert parse_pasted_list("EU-0123456789abcdef-123456") is None
