import { describe, expect, it } from "vitest";
import { STOREFRONT_LOGOS, storefrontLogo } from "./storefrontLogos";

describe("storefrontLogo", () => {
  it("uses the MDI mark where the font has one", () => {
    expect(storefrontLogo("gog")).toEqual({ kind: "mdi", icon: "mdi-gog" });
  });

  it("carries an SVG path for stores MDI lacks", () => {
    expect(storefrontLogo("epic")?.kind).toBe("svg");
    expect(storefrontLogo("battlenet")?.kind).toBe("svg");
  });

  it("has none for an unknown store", () => {
    expect(storefrontLogo("itch")).toBeNull();
  });

  it("names only MDI icons or path data", () => {
    for (const logo of Object.values(STOREFRONT_LOGOS)) {
      if (logo.kind === "mdi") expect(logo.icon).toMatch(/^mdi-[a-z0-9-]+$/);
      else expect(logo.path).toMatch(/^M/);
    }
  });
});
