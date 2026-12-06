import { describe, expect, it } from "vitest";
import { isScopedToPlatform } from "./index";

describe("isScopedToPlatform", () => {
  it.each([
    [{ platform_ids: [7] }, true],
    [{ platform_id: 7 }, true],
    [{ platform_ids: [7, 8] }, false],
    [{ platform_ids: [8] }, false],
    [{ platform_ids: [] }, false],
    [{}, false],
    [null, false],
  ])("treats %j as scoped to platform 7: %s", (criteria, scoped) => {
    expect(isScopedToPlatform(criteria, 7)).toBe(scoped);
  });
});
