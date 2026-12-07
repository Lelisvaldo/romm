import { describe, expect, it } from "vitest";
import {
  activeStorefront,
  displayTags,
  formatPlaytime,
  romStoreSummary,
  romVrLevel,
  showcaseGalleryQuery,
  storefrontIcon,
  storefrontLaunchUrl,
  storefrontName,
} from "./storefront";

const labels = { VR_TAG: "VR", VR_ONLY_TAG: "Só VR" };

describe("romVrLevel", () => {
  it("reads VR-only before VR", () => {
    expect(romVrLevel(["steam-1", "VR", "Só VR"], labels)).toBe("only");
  });

  it("reads optional VR", () => {
    expect(romVrLevel(["VR"], labels)).toBe("optional");
  });

  it("is null without a VR tag", () => {
    expect(romVrLevel(["steam-1"], labels)).toBeNull();
    expect(romVrLevel(null, labels)).toBeNull();
  });
});

describe("storefrontLaunchUrl", () => {
  it("opens a Steam game through the Steam client", () => {
    expect(storefrontLaunchUrl({ storefront: "steam", steam_id: 546560 })).toBe(
      "steam://rungameid/546560",
    );
  });

  it("opens another store's game through its copy", () => {
    const copy = {
      storefront: "gog",
      app_id: 1,
      playtime_minutes: 0,
      last_played_at: null,
      launch_url: "goggalaxy://openGameView/1",
      store_url: "",
    };
    expect(
      storefrontLaunchUrl({ storefront: "gog", storefront_copies: [copy] }),
    ).toBe("goggalaxy://openGameView/1");
  });

  it("opens the copy the user picked over the game's own store", () => {
    const gog = {
      storefront: "gog",
      app_id: 1,
      playtime_minutes: 0,
      last_played_at: null,
      launch_url: "goggalaxy://openGameView/1",
      store_url: "",
    };
    const rom = { storefront: "steam", steam_id: 2, storefront_copies: [gog] };
    expect(storefrontLaunchUrl(rom, "gog")).toBe("goggalaxy://openGameView/1");
    expect(storefrontLaunchUrl(rom, "epic")).toBe("steam://rungameid/2");
    expect(activeStorefront(rom, "gog")).toBe("gog");
    expect(activeStorefront(rom)).toBe("steam");
  });

  it("has no link without a known store and id", () => {
    expect(
      storefrontLaunchUrl({ storefront: null, steam_id: 546560 }),
    ).toBeNull();
    expect(
      storefrontLaunchUrl({ storefront: "steam", steam_id: null }),
    ).toBeNull();
  });
});

describe("storefrontName", () => {
  it("names known stores and falls back to the slug", () => {
    expect(storefrontName("steam")).toBe("Steam");
    expect(storefrontName("gog")).toBe("GOG");
    expect(storefrontName("epic")).toBe("Epic");
    expect(storefrontName("xbox")).toBe("Xbox");
    expect(storefrontName("itch")).toBe("itch");
  });
});

describe("formatPlaytime", () => {
  it("shows minutes under an hour, rounded hours above", () => {
    expect(formatPlaytime(40)).toBe("40 min");
    expect(formatPlaytime(725)).toBe("12 h");
  });

  it("is null for a game never played", () => {
    expect(formatPlaytime(0)).toBeNull();
  });
});

describe("romStoreSummary", () => {
  const copy = (
    storefront: string,
    playtime_minutes: number,
    last_played_at: string | null,
  ) => ({
    storefront,
    app_id: 1,
    playtime_minutes,
    last_played_at,
    launch_url: "",
    store_url: "",
  });

  it("joins the rom's store with its copies' and adds their playtime", () => {
    const summary = romStoreSummary({
      storefront: "steam",
      storefront_copies: [
        copy("steam", 30, "2024-01-01T00:00:00Z"),
        copy("gog", 90, "2025-06-01T00:00:00Z"),
      ],
    });

    expect(summary).toEqual({
      storefronts: ["steam", "gog"],
      playtimeMinutes: 120,
      lastPlayedAt: "2025-06-01T00:00:00Z",
      owned: true,
    });
  });

  it("knows no playtime for a game without copies", () => {
    expect(romStoreSummary({ storefront: null })).toEqual({
      storefronts: [],
      playtimeMinutes: 0,
      lastPlayedAt: null,
      owned: false,
    });
  });
});

describe("displayTags", () => {
  it("drops the store id and the VR labels", () => {
    expect(
      displayTags(
        [
          "steam-546560",
          "gog-1409964317",
          "epic-Fern",
          "xbox-1659804324",
          "VR",
          "Só VR",
          "Beta",
        ],
        labels,
      ),
    ).toEqual(["Beta"]);
  });
});

describe("storefrontIcon", () => {
  it("uses a store's own mark where MDI has one", () => {
    expect(storefrontIcon("steam")).toBe("mdi-steam");
    expect(storefrontIcon("xbox")).toBe("mdi-microsoft-xbox");
    expect(storefrontIcon("gog")).toBe("mdi-gog");
    expect(storefrontIcon("epic")).toBe("mdi-storefront-outline");
    expect(storefrontIcon(null)).toBe("mdi-storefront-outline");
  });
});

describe("showcaseGalleryQuery", () => {
  it("filters a store's games by ownership", () => {
    expect(showcaseGalleryQuery("epic", "VR")).toEqual({
      filterOwnedOnEpic: "true",
    });
  });

  it("filters the VR entry by its tag", () => {
    expect(showcaseGalleryQuery("vr", "VR")).toEqual({ tags: "VR" });
  });

  it("leaves an unknown store unfiltered", () => {
    expect(showcaseGalleryQuery("humble", "VR")).toEqual({});
  });
});
