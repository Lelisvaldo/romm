import { describe, expect, it } from "vitest";
import {
  formatPlaytime,
  romVrLevel,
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
    expect(storefrontLaunchUrl("steam", 546560)).toBe(
      "steam://rungameid/546560",
    );
  });

  it("has no link without a known store and id", () => {
    expect(storefrontLaunchUrl(null, 546560)).toBeNull();
    expect(storefrontLaunchUrl("steam", null)).toBeNull();
  });
});

describe("storefrontName", () => {
  it("names known stores and falls back to the slug", () => {
    expect(storefrontName("steam")).toBe("Steam");
    expect(storefrontName("gog")).toBe("gog");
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
