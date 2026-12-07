import asyncio
from typing import Final, Literal, NotRequired, TypedDict

from adapters.services.steamgriddb import SteamGridDBService
from adapters.services.steamgriddb_types import (
    SGDBDimension,
    SGDBGame,
    SGDBStyle,
    SGDBType,
)
from config import STEAMGRIDDB_API_KEY
from logger.logger import log

from .base_handler import CoverResource, CoverResult, MetadataHandler

# Cover searches in order, each (styles, dimensions): the official-looking
# portrait grid first, then any portrait grid, then any of the other shapes.
COVER_PREFERENCES: Final[
    tuple[tuple[tuple[SGDBStyle, ...] | None, tuple[SGDBDimension, ...] | None], ...]
] = (
    ((SGDBStyle.ALTERNATE,), (SGDBDimension.STEAM_VERTICAL,)),
    (None, (SGDBDimension.STEAM_VERTICAL,)),
    (None, None),
)


class SGDBRom(TypedDict):
    sgdb_id: int | None
    url_cover: NotRequired[str]


class SGDBBaseHandler(MetadataHandler):
    def __init__(self) -> None:
        self.sgdb_service = SteamGridDBService()
        self.min_similarity_score: Final = 0.98

    @classmethod
    def is_enabled(cls) -> bool:
        return bool(STEAMGRIDDB_API_KEY)

    async def heartbeat(self) -> bool:
        async def probe() -> bool:
            return bool(await self.sgdb_service.get_game_by_id(1))

        return await self._heartbeat("SteamGridDB API", probe)

    async def get_rom_by_id(self, sgdb_id: int) -> SGDBRom:
        """Get ROM details by SteamGridDB ID."""
        if not self.is_enabled():
            return SGDBRom(sgdb_id=None)

        try:
            game = await self.sgdb_service.get_game_by_id(sgdb_id)
            if not game:
                return SGDBRom(sgdb_id=None)

            return await self._rom_for(game)
        except Exception as e:
            log.warning(f"Failed to fetch ROM by SteamGridDB ID {sgdb_id}: {e}")
            raise

    async def get_rom_by_steam_id(self, steam_id: int) -> SGDBRom:
        """Get ROM details by the game's Steam app ID."""
        if not self.is_enabled():
            return SGDBRom(sgdb_id=None)

        try:
            game = await self.sgdb_service.get_game_by_steam_id(steam_id)
            if not game:
                return SGDBRom(sgdb_id=None)
            return await self._rom_for(game)
        except Exception as e:
            log.warning(f"Failed to fetch ROM by Steam app ID {steam_id}: {e}")
            raise

    async def _rom_for(self, game: SGDBGame) -> SGDBRom:
        result = SGDBRom(sgdb_id=game["id"])
        if url := await self._best_cover_url(game["id"], game["name"]):
            result["url_cover"] = url
        return result

    async def _best_cover_url(self, game_id: int, game_name: str) -> str | None:
        """The first safe, static cover in COVER_PREFERENCES order."""
        for styles, dimensions in COVER_PREFERENCES:
            details = await self._get_game_covers(
                game_id=game_id,
                game_name=game_name,
                styles=styles,
                **({"dimensions": dimensions} if dimensions else {}),
                types=(SGDBType.STATIC,),
                is_nsfw=False,
                is_humor=False,
                is_epilepsy=False,
            )
            url = next((res["url"] for res in details["resources"] if res["url"]), None)
            if url:
                return url
        return None

    async def get_details(self, search_term: str) -> list[CoverResult]:
        if not self.is_enabled():
            return []

        games = await self.sgdb_service.search_games(term=search_term)
        if not games:
            log.debug(f"Could not find '{search_term}' on SteamGridDB")
            return []

        # Fetch every content variant so the picker can toggle cover filters.
        tasks = [
            self._get_game_covers(
                game_id=game["id"],
                game_name=game["name"],
                is_nsfw="any",
                is_humor="any",
                is_epilepsy="any",
            )
            for game in games
        ]
        results = await asyncio.gather(*tasks)

        return list(filter(None, results))

    async def get_details_by_names(self, game_names: list[str]) -> SGDBRom:
        """Get ROM details by candidate game names, raising when the lookup fails."""
        if not self.is_enabled():
            return SGDBRom(sgdb_id=None)

        try:
            for game_name in game_names:
                search_term = self.normalize_search_term(
                    game_name, remove_articles=False
                )
                games = await self.sgdb_service.search_games(term=search_term)
                if not games:
                    log.debug(f"Could not find '{search_term}' on SteamGridDB")
                    continue

                games_by_name: dict[str, SGDBGame] = {}
                for game in games:
                    if (
                        game["name"] not in games_by_name
                        or game["id"] < games_by_name[game["name"]]["id"]
                    ):
                        games_by_name[game["name"]] = game

                best_match, best_score = self.find_best_match(
                    search_term,
                    list(games_by_name.keys()),
                    min_similarity_score=self.min_similarity_score,
                )
                if best_match:
                    url = await self._best_cover_url(
                        games_by_name[best_match]["id"],
                        games_by_name[best_match]["name"],
                    )
                    if url:
                        log.debug(
                            f"Found match for '{search_term}' -> '{best_match}' (score: {best_score:.3f})"
                        )
                        return SGDBRom(
                            sgdb_id=games_by_name[best_match]["id"],
                            url_cover=url,
                        )
        except Exception as e:
            log.error(
                f"Failed to fetch SteamGridDB details for '{', '.join(game_names)}': {e}"
            )
            raise

        log.debug(f"No good match found for '{', '.join(game_names)}' on SteamGridDB")
        return SGDBRom(sgdb_id=None)

    async def _get_game_covers(
        self,
        game_id: int,
        game_name: str,
        dimensions: tuple[SGDBDimension, ...] = (
            SGDBDimension.STEAM_VERTICAL,
            SGDBDimension.GOG_GALAXY_TILE,
            SGDBDimension.GOG_GALAXY_COVER,
            SGDBDimension.SQUARE_512,
            SGDBDimension.SQUARE_1024,
        ),
        styles: tuple[SGDBStyle, ...] | None = None,
        types: tuple[SGDBType, ...] = (SGDBType.STATIC, SGDBType.ANIMATED),
        is_nsfw: bool | Literal["any"] | None = None,
        is_humor: bool | Literal["any"] | None = None,
        is_epilepsy: bool | Literal["any"] | None = None,
    ) -> CoverResult:
        game_covers = [
            cover
            async for cover in self.sgdb_service.iter_grids_for_game(
                game_id=game_id,
                styles=styles,
                dimensions=dimensions,
                types=types,
                is_nsfw=is_nsfw,
                is_humor=is_humor,
                is_epilepsy=is_epilepsy,
            )
            # Locked grids serve a DMCA takedown placeholder instead of the artwork.
            if not cover.get("lock")
        ]
        if not game_covers:
            return CoverResult(name=game_name, resources=[])

        return CoverResult(
            name=game_name,
            resources=[
                CoverResource(
                    thumb=cover["thumb"],
                    url=cover["url"],
                    type="animated" if cover["thumb"].endswith(".webm") else "static",
                    width=cover.get("width") or 0,
                    height=cover.get("height") or 0,
                    style=cover.get("style") or "",
                    author=(cover.get("author") or {}).get("name") or "",
                    score=cover.get("score") or 0,
                    nsfw=bool(cover.get("nsfw")),
                    humor=bool(cover.get("humor")),
                    epilepsy=bool(cover.get("epilepsy")),
                )
                for cover in game_covers
            ],
        )


sgdb_handler = SGDBBaseHandler()
