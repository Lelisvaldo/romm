import { describe, expect, it } from "vitest";
import { dailyCronTime, latestSync, weeklyCronTime } from "./index";

const account = (last_synced_at: string | null) => ({
  storefront: "steam",
  username: "x",
  owned: 0,
  last_synced_at,
});

describe("dailyCronTime", () => {
  it("reads a once-a-day UTC schedule in local time", () => {
    const local = (h: number, m: number) => {
      const at = new Date(Date.UTC(2026, 11, 6, h, m));
      const pad = (n: number) => String(n).padStart(2, "0");
      return `${pad(at.getHours())}:${pad(at.getMinutes())}`;
    };
    const day = new Date(Date.UTC(2026, 11, 6));
    expect(dailyCronTime("30 4 * * *", day)).toBe(local(4, 30));
    expect(dailyCronTime("0 5 * * *", day)).toBe(local(5, 0));
  });

  it("is null for any other schedule", () => {
    expect(dailyCronTime("*/30 * * * *")).toBeNull();
    expect(dailyCronTime("0 2 * * 1")).toBeNull();
    expect(dailyCronTime("")).toBeNull();
  });
});

describe("latestSync", () => {
  it("picks the most recent sync and skips accounts never synced", () => {
    expect(
      latestSync([
        account("2026-12-01T10:00:00Z"),
        account(null),
        account("2026-12-06T12:51:00Z"),
      ]),
    ).toBe("2026-12-06T12:51:00Z");
    expect(latestSync([account(null)])).toBeNull();
  });
});

describe("weeklyCronTime", () => {
  it("reads a once-a-week cron as a local weekday and time", () => {
    const at = new Date(Date.UTC(2024, 0, 8, 5, 0));
    expect(weeklyCronTime("0 5 * * 1")).toEqual({
      weekday: at.toLocaleDateString(undefined, { weekday: "long" }),
      time: `${String(at.getHours()).padStart(2, "0")}:00`,
    });
  });

  it("is null for any other schedule", () => {
    expect(weeklyCronTime("0 5 * * *")).toBeNull();
    expect(weeklyCronTime("0 5 * * 1-5")).toBeNull();
  });
});
