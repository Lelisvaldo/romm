from pathlib import Path

import pytest

from handler.storefront_rules import (
    REASON_MANUAL,
    REASON_SEPARATE_PART,
    REASON_SERVER_OR_TEST,
    REASON_UNAVAILABLE,
    REASON_UTILITY,
    AppOverride,
    AppVerdict,
    StoreAppFacts,
    StorefrontRules,
    classify_steam_app,
    load_storefront_rules,
    parse_storefront_rules,
    steam_facts,
)
from models.storefront_app import StorefrontAppStatus, StorefrontAppVR

GAME = StoreAppFacts(found=True, app_type="game")


def _details(**extra: object) -> dict[str, object]:
    return {"type": "game", "name": "A game", "steam_appid": 1, **extra}


def test_reads_type_categories_genres_and_parent_from_appdetails():
    facts = steam_facts(
        _details(
            type="DLC",
            categories=[{"id": 54, "description": "VR Only"}],
            genres=[{"id": "57", "description": "Utilities"}],
            fullgame={"appid": "19830", "name": "Rainbow Six 3"},
        ),
        found=True,
    )

    assert facts == StoreAppFacts(
        found=True,
        app_type="dlc",
        category_ids=frozenset({54}),
        genres=frozenset({"57", "utilities"}),
        parent_app_id=19830,
    )


def test_a_missing_app_has_no_facts_but_its_absence():
    assert steam_facts(None, found=False) == StoreAppFacts(found=False)


def test_a_plain_game_stays_a_game():
    assert classify_steam_app("Half-Life 2", GAME) == AppVerdict()


def test_an_app_the_store_never_answered_for_stays_a_game():
    assert classify_steam_app("Half-Life 2", StoreAppFacts()) == AppVerdict()


@pytest.mark.parametrize("app_type", ["application", "tool", "demo", "video"])
def test_an_app_that_is_not_a_game_is_ignored(app_type: str):
    verdict = classify_steam_app("X", StoreAppFacts(found=True, app_type=app_type))

    assert verdict.status == StorefrontAppStatus.IGNORED
    assert verdict.reason == f"not_a_game:{app_type}"


def test_an_app_gone_from_the_store_is_ignored():
    verdict = classify_steam_app("Old", StoreAppFacts(found=False))

    assert verdict == AppVerdict(StorefrontAppStatus.IGNORED, REASON_UNAVAILABLE)


def test_a_dlc_goes_on_its_game():
    verdict = classify_steam_app(
        "Expansion", StoreAppFacts(found=True, app_type="dlc", parent_app_id=10)
    )

    assert verdict == AppVerdict(StorefrontAppStatus.DLC, "dlc", parent_app_id=10)


def test_a_utility_sold_as_a_game_is_ignored():
    facts = StoreAppFacts(found=True, app_type="game", genres=frozenset({"57"}))

    verdict = classify_steam_app("Wallpaper Engine", facts)

    assert verdict == AppVerdict(StorefrontAppStatus.IGNORED, REASON_UTILITY)


@pytest.mark.parametrize(
    "name",
    [
        "Rainbow Six Siege - PTS",
        "Tom Clancy's The Division Public Test",
        "Some Game Test Server",
        "ARK Dedicated Server",
        "Source SDK",
        "Game Playtest",
    ],
)
def test_servers_and_test_builds_are_ignored(name: str):
    verdict = classify_steam_app(name, GAME)

    assert verdict == AppVerdict(StorefrontAppStatus.IGNORED, REASON_SERVER_OR_TEST)


@pytest.mark.parametrize(
    "name", ["Testament", "Sdkfz Tank Sim", "Contest of Champions"]
)
def test_a_name_merely_containing_a_test_word_stays_a_game(name: str):
    assert classify_steam_app(name, GAME).status == StorefrontAppStatus.GAME


def test_a_multiplayer_part_sold_on_its_own_is_ignored():
    verdict = classify_steam_app("Call of Duty: Black Ops - Multiplayer", GAME)

    assert verdict == AppVerdict(StorefrontAppStatus.IGNORED, REASON_SEPARATE_PART)


def test_a_game_named_after_multiplayer_stays_a_game():
    assert classify_steam_app("Multiplayer Party", GAME).status == "game"


@pytest.mark.parametrize(
    ("category_ids", "vr"),
    [
        ({54}, StorefrontAppVR.ONLY),
        ({53}, StorefrontAppVR.OPTIONAL),
        ({53, 54}, StorefrontAppVR.ONLY),
        ({2}, StorefrontAppVR.NONE),
    ],
)
def test_vr_support_comes_from_the_categories(
    category_ids: set[int], vr: StorefrontAppVR
):
    facts = StoreAppFacts(
        found=True, app_type="game", category_ids=frozenset(category_ids)
    )

    assert classify_steam_app("X", facts).vr == vr


def test_a_manual_vr_rule_wins():
    verdict = classify_steam_app(
        "Moss: The Forgotten Relic", GAME, AppOverride(vr=StorefrontAppVR.ONLY)
    )

    assert verdict == AppVerdict(vr=StorefrontAppVR.ONLY)


def test_a_manual_dlc_rule_moves_a_game_onto_another():
    verdict = classify_steam_app(
        "Rainbow Six 3: Athena Sword",
        GAME,
        AppOverride(status=StorefrontAppStatus.DLC, parent_app_id=19830),
    )

    assert verdict == AppVerdict(
        StorefrontAppStatus.DLC, REASON_MANUAL, parent_app_id=19830
    )


def test_a_manual_game_rule_keeps_an_app_the_rules_ignore():
    facts = StoreAppFacts(found=True, app_type="game", category_ids=frozenset({53}))

    verdict = classify_steam_app(
        "Game SDK", facts, AppOverride(status=StorefrontAppStatus.GAME)
    )

    assert verdict == AppVerdict(vr=StorefrontAppVR.OPTIONAL)


def test_a_manual_ignore_rule_keeps_its_reason():
    verdict = classify_steam_app(
        "X", GAME, AppOverride(status=StorefrontAppStatus.IGNORED, reason="dup")
    )

    assert verdict == AppVerdict(StorefrontAppStatus.IGNORED, "dup")


def test_vr_tags_use_the_configured_labels():
    rules = StorefrontRules(tag_vr="VR", tag_vr_only="Só VR")

    assert rules.tags_for(AppVerdict(vr=StorefrontAppVR.ONLY)) == ["VR", "Só VR"]
    assert rules.tags_for(AppVerdict(vr=StorefrontAppVR.OPTIONAL)) == ["VR"]
    assert rules.tags_for(AppVerdict()) == []


def test_parses_the_rules_file_skipping_bad_entries():
    rules = parse_storefront_rules(
        {
            "tags": {"vr_only": "Só VR"},
            "steam": {
                "apps": {
                    3914860: {"vr": "only"},
                    "19840": {"dlc_of": 19830},
                    1: {"ignore": "not mine"},
                    2: {"game": True},
                    3: {"vr": "sometimes"},
                    4: "nonsense",
                }
            },
        }
    )

    assert (rules.tag_vr, rules.tag_vr_only) == ("VR", "Só VR")
    assert rules.override_for("steam", 3914860) == AppOverride(vr=StorefrontAppVR.ONLY)
    assert rules.override_for("steam", 19840) == AppOverride(
        status=StorefrontAppStatus.DLC, parent_app_id=19830
    )
    assert rules.override_for("steam", 1) == AppOverride(
        status=StorefrontAppStatus.IGNORED, reason="not mine"
    )
    assert rules.override_for("steam", 2) == AppOverride(
        status=StorefrontAppStatus.GAME
    )
    assert rules.override_for("steam", 3) is None
    assert rules.override_for("steam", 4) is None


def test_a_missing_or_broken_rules_file_gives_the_defaults(tmp_path: Path):
    assert load_storefront_rules(str(tmp_path / "missing.yml")) == StorefrontRules()
    broken = tmp_path / "broken.yml"
    broken.write_text("steam: [unclosed")

    assert load_storefront_rules(str(broken)) == StorefrontRules()


def test_loads_the_rules_file(tmp_path: Path):
    path = tmp_path / "storefront_rules.yml"
    path.write_text("steam:\n  apps:\n    3914860: {vr: only}\n", encoding="utf-8")

    rules = load_storefront_rules(str(path))

    assert rules.override_for("steam", 3914860) == AppOverride(vr=StorefrontAppVR.ONLY)
