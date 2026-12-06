import { describe, expect, it } from "vitest";
import storeHeartbeat from "@/stores/heartbeat";
import { navDestinationAt, visibleNavTargets } from "./index";

describe("navDestinationAt", () => {
  it.each([
    ["/", "home"],
    ["/platforms", "platforms"],
    ["/platforms/", "platforms"],
    ["/platform/12", "platforms"],
    ["/pc", "pc"],
    ["/collections", "collections"],
    ["/collection/smart/3", "collections"],
    ["/search", "search"],
  ])("puts %s under %s", (path, id) => {
    expect(navDestinationAt(path)).toBe(id);
  });

  it("puts a PC collection under the PC tab", () => {
    expect(navDestinationAt("/collection/smart/2", new Set([1, 2]))).toBe("pc");
    expect(navDestinationAt("/collection/smart/3", new Set([1, 2]))).toBe(
      "collections",
    );
  });

  it.each(["/platform-invalid", "/collectionsx", "/searching", "/rom/7"])(
    "leaves %s outside every destination",
    (path) => {
      expect(navDestinationAt(path)).toBeNull();
    },
  );
});

describe("visibleNavTargets", () => {
  function setStoreLibrary(enabled: boolean) {
    storeHeartbeat().value.METADATA_SOURCES.STEAM_LIBRARY_ENABLED = enabled;
  }

  it("shows the PC tab once a store library can be imported", () => {
    setStoreLibrary(true);

    expect(visibleNavTargets().map(({ id }) => id)).toEqual([
      "home",
      "platforms",
      "pc",
      "collections",
      "search",
    ]);
  });

  it("hides the PC tab without a store library", () => {
    setStoreLibrary(false);

    expect(visibleNavTargets().map(({ id }) => id)).not.toContain("pc");
  });
});
