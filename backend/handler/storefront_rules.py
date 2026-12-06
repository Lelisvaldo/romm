"""Which apps a store sells become library games, DLC on a game's page, or nothing."""

import os
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

import yaml

from config.config_manager import ROMM_USER_CONFIG_PATH
from logger.logger import log
from models.rom import RomStorefront
from models.storefront_app import StorefrontAppStatus, StorefrontAppVR
from utils.platform_slugs import UniversalPlatformSlug as UPS

STOREFRONT_RULES_FILE: Final = f"{ROMM_USER_CONFIG_PATH}/storefront_rules.yml"
# Where every store's games without a file go.
STOREFRONT_LIBRARY_PLATFORM: Final = UPS.WIN

# Stable codes stored as an ignored or DLC app's reason.
REASON_NOT_A_GAME: Final = "not_a_game"
REASON_UNAVAILABLE: Final = "unavailable"
REASON_UTILITY: Final = "utility"
REASON_SERVER_OR_TEST: Final = "server_or_test"
REASON_SEPARATE_PART: Final = "separate_part"
REASON_MANUAL: Final = "manual"

STEAM_GAME_TYPE: Final = "game"
# Store types sold as an add-on to a game, which Steam links with `fullgame`.
STEAM_ADDON_TYPES: Final = frozenset({"dlc", "music"})
STEAM_VR_ONLY_CATEGORY: Final = 54
STEAM_VR_SUPPORTED_CATEGORY: Final = 53
# Matched on the genre id and on its English name, which appdetails sends.
STEAM_UTILITY_GENRES: Final = frozenset({"57", "utilities"})

SERVER_OR_TEST_NAME_RE: Final = re.compile(
    r"\b(?:PTS|Public Test|Test Server|Dedicated Server|SDK|Playtest)\b",
    re.IGNORECASE,
)
# A game's multiplayer sold as an app of its own, "<game> - Multiplayer".
SEPARATE_PART_NAME_RE: Final = re.compile(r"\s[-–:]\s*Multiplayer\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class StoreAppFacts:
    """What a store says about an app; `found` is None until the store answers."""

    found: bool | None = None
    app_type: str | None = None
    category_ids: frozenset[int] = frozenset()
    genres: frozenset[str] = frozenset()
    parent_app_id: int | None = None


@dataclass(frozen=True)
class AppOverride:
    status: StorefrontAppStatus | None = None
    reason: str | None = None
    vr: StorefrontAppVR | None = None
    parent_app_id: int | None = None


@dataclass(frozen=True)
class AppVerdict:
    status: StorefrontAppStatus = StorefrontAppStatus.GAME
    reason: str | None = None
    vr: StorefrontAppVR = StorefrontAppVR.NONE
    parent_app_id: int | None = None


@dataclass(frozen=True)
class StorefrontRules:
    tag_vr: str = "VR"
    tag_vr_only: str = "VR Only"
    overrides: Mapping[str, Mapping[int, AppOverride]] = field(default_factory=dict)

    def override_for(self, storefront: str, app_id: int) -> AppOverride | None:
        return self.overrides.get(storefront, {}).get(app_id)

    def tags_for(self, verdict: AppVerdict) -> list[str]:
        """The filename tags a game's VR support gives its card."""
        if verdict.vr == StorefrontAppVR.ONLY:
            return [self.tag_vr, self.tag_vr_only]
        if verdict.vr == StorefrontAppVR.OPTIONAL:
            return [self.tag_vr]
        return []


def _parse_override(raw: Any) -> AppOverride:
    if not isinstance(raw, Mapping):
        raise ValueError("expected a mapping")
    status: StorefrontAppStatus | None = None
    reason: str | None = None
    parent: int | None = None
    if raw.get("game"):
        status = StorefrontAppStatus.GAME
    if "ignore" in raw:
        status = StorefrontAppStatus.IGNORED
        reason = str(raw["ignore"]) if isinstance(raw["ignore"], str) else None
    if "dlc_of" in raw:
        status = StorefrontAppStatus.DLC
        parent = int(raw["dlc_of"])
    vr = StorefrontAppVR(raw["vr"]) if raw.get("vr") is not None else None
    return AppOverride(status=status, reason=reason, vr=vr, parent_app_id=parent)


def parse_storefront_rules(raw: Any) -> StorefrontRules:
    """Read the rules file's content, skipping each entry it can't understand.

    The file looks like:

        tags: {vr: VR, vr_only: VR Only}
        steam:
          apps:
            3914860: {vr: only}
            19840: {dlc_of: 19830}
            12345: {ignore: "a reason"}
            67890: {game: true}
    """
    if not isinstance(raw, Mapping):
        return StorefrontRules()

    raw_tags = raw.get("tags")
    tags: Mapping[str, Any] = raw_tags if isinstance(raw_tags, Mapping) else {}
    overrides: dict[str, dict[int, AppOverride]] = {}
    for storefront in RomStorefront:
        section = raw.get(storefront.value)
        apps = section.get("apps") if isinstance(section, Mapping) else None
        if not isinstance(apps, Mapping):
            continue
        parsed: dict[int, AppOverride] = {}
        for app_id, entry in apps.items():
            try:
                parsed[int(app_id)] = _parse_override(entry)
            except (TypeError, ValueError) as exc:
                log.warning(f"Skipping {storefront.value} app {app_id!r} rule: {exc}")
        overrides[storefront.value] = parsed

    defaults = StorefrontRules()
    return StorefrontRules(
        tag_vr=str(tags.get("vr") or defaults.tag_vr),
        tag_vr_only=str(tags.get("vr_only") or defaults.tag_vr_only),
        overrides=overrides,
    )


def load_storefront_rules(path: str = STOREFRONT_RULES_FILE) -> StorefrontRules:
    """The rules in `path`, or the defaults when it is missing or unreadable."""
    if not os.path.isfile(path):
        return StorefrontRules()
    try:
        with open(path, encoding="utf-8") as rules_file:
            return parse_storefront_rules(yaml.safe_load(rules_file))
    except (OSError, yaml.YAMLError) as exc:
        log.error(f"Couldn't read {path}, using the default store rules: {exc}")
        return StorefrontRules()


def steam_facts(details: Mapping[str, Any] | None, *, found: bool) -> StoreAppFacts:
    """The facts a Steam appdetails reply gives, or a missing app's."""
    if not found or details is None:
        return StoreAppFacts(found=False)

    categories = details.get("categories") or []
    genres = details.get("genres") or []
    fullgame = details.get("fullgame")
    parent = fullgame.get("appid") if isinstance(fullgame, Mapping) else None
    return StoreAppFacts(
        found=True,
        app_type=str(details.get("type") or "").lower() or None,
        category_ids=frozenset(
            int(c["id"]) for c in categories if isinstance(c, Mapping) and "id" in c
        ),
        genres=frozenset(
            str(value).lower()
            for g in genres
            if isinstance(g, Mapping)
            for value in (g.get("id"), g.get("description"))
            if value
        ),
        parent_app_id=int(parent) if parent and str(parent).isdigit() else None,
    )


def _steam_vr(category_ids: Collection[int]) -> StorefrontAppVR:
    if STEAM_VR_ONLY_CATEGORY in category_ids:
        return StorefrontAppVR.ONLY
    if STEAM_VR_SUPPORTED_CATEGORY in category_ids:
        return StorefrontAppVR.OPTIONAL
    return StorefrontAppVR.NONE


def _steam_auto_verdict(name: str, facts: StoreAppFacts) -> AppVerdict:
    if facts.found is False:
        return AppVerdict(StorefrontAppStatus.IGNORED, REASON_UNAVAILABLE)
    if facts.app_type in STEAM_ADDON_TYPES:
        return AppVerdict(
            StorefrontAppStatus.DLC, facts.app_type, parent_app_id=facts.parent_app_id
        )
    if facts.app_type and facts.app_type != STEAM_GAME_TYPE:
        return AppVerdict(
            StorefrontAppStatus.IGNORED, f"{REASON_NOT_A_GAME}:{facts.app_type}"
        )
    if facts.genres & STEAM_UTILITY_GENRES:
        return AppVerdict(StorefrontAppStatus.IGNORED, REASON_UTILITY)
    # Name rules hold before the store answers, as they need only the name.
    if SERVER_OR_TEST_NAME_RE.search(name):
        return AppVerdict(StorefrontAppStatus.IGNORED, REASON_SERVER_OR_TEST)
    if SEPARATE_PART_NAME_RE.search(name):
        return AppVerdict(StorefrontAppStatus.IGNORED, REASON_SEPARATE_PART)
    return AppVerdict(vr=_steam_vr(facts.category_ids))


def classify_steam_app(
    name: str, facts: StoreAppFacts, override: AppOverride | None = None
) -> AppVerdict:
    """Classify a Steam app from its name and store facts, a manual rule winning.

    An app the store hasn't answered for yet stays a game unless its name
    rules it out, so a failed lookup never hides one.
    """
    verdict = _steam_auto_verdict(name, facts)
    if override is None:
        return verdict

    status = override.status or verdict.status
    if override.status == StorefrontAppStatus.GAME:
        reason = None
        parent = None
    elif override.status is not None:
        reason = override.reason or REASON_MANUAL
        parent = override.parent_app_id
    else:
        reason = verdict.reason
        parent = verdict.parent_app_id
    vr = override.vr or (
        _steam_vr(facts.category_ids)
        if status == StorefrontAppStatus.GAME
        else verdict.vr
    )
    return AppVerdict(status=status, reason=reason, vr=vr, parent_app_id=parent)
