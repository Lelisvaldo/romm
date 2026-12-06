import { describe, expect, it } from "vitest";
import {
  getListColumns,
  getListGridTemplate,
  getSortOptions,
  isListSortKey,
  isSortableColumn,
} from "@/components/Gallery/listColumns";

describe("list column sort keys", () => {
  it("recognises every sortable column as a sort key", () => {
    // A sortable column missing here is silently stuck ascending and
    // unhighlighted: the header reads both off `isListSortKey`.
    for (const column of getListColumns(true).filter(isSortableColumn)) {
      expect(isListSortKey(column.key)).toBe(true);
    }
  });

  it("recognises the platform column, which a hand-kept copy had dropped", () => {
    expect(isListSortKey("platform_id")).toBe(true);
  });

  it("rejects display-only columns and unknown keys", () => {
    expect(isListSortKey("cover")).toBe(false);
    expect(isListSortKey("actions")).toBe(false);
    expect(isListSortKey("last_played")).toBe(false);
  });
});

describe("grid-mode sort options", () => {
  it("offers exactly the axes the list headers make clickable", () => {
    expect(getSortOptions(true).map((option) => option.key)).toEqual([
      "name",
      "platform_id",
      "fs_size_bytes",
      "created_at",
      "first_release_date",
      "average_rating",
      "hltb_main_story",
    ]);
  });

  it("labels each axis with its column header", () => {
    const labels = new Map(
      getListColumns(true)
        .filter(isSortableColumn)
        .map((column) => [column.key, column.label]),
    );
    for (const option of getSortOptions(true)) {
      expect(option.label).toBe(labels.get(option.key));
    }
  });

  it("drops the platform axis on single-platform surfaces", () => {
    const keys = getSortOptions(false).map((option) => option.key);
    expect(keys).not.toContain("platform_id");
    expect(keys).toContain("name");
  });
});

describe("store columns", () => {
  it("swap the language and region columns for the store's facts", () => {
    const keys = getListColumns(true, true).map((column) => column.key);

    expect(keys).toContain("storefront");
    expect(keys).toContain("store_status");
    expect(keys).toContain("store_playtime");
    expect(keys).toContain("store_last_played");
    expect(keys).not.toContain("languages");
    expect(keys).not.toContain("regions");
  });

  it("give the grid one track per column", () => {
    for (const showStore of [false, true]) {
      const tracks = getListGridTemplate(true, showStore).split(" ");
      // The title's minmax() holds one space of its own.
      expect(tracks.length - 1).toBe(getListColumns(true, showStore).length);
    }
  });

  it("keep the default grid as it was", () => {
    expect(getListGridTemplate(false)).toMatch(
      / 88px 96px 96px 56px 72px 110px 110px 88px$/,
    );
  });
});
