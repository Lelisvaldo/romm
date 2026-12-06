import { describe, expect, it } from "vitest";
import { smallPlatformMdiIcon } from "./platformIcons";

describe("smallPlatformMdiIcon", () => {
  it("draws PC with the MDI desktop tower", () => {
    expect(smallPlatformMdiIcon("win")).toBe("mdi-desktop-tower");
    expect(smallPlatformMdiIcon(" WIN ")).toBe("mdi-desktop-tower");
  });

  it("leaves every other platform on its own icon", () => {
    expect(smallPlatformMdiIcon("snes")).toBeNull();
    expect(smallPlatformMdiIcon(null)).toBeNull();
  });
});
