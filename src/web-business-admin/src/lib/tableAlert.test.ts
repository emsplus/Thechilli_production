import { describe, expect, it } from "vitest";
import { minutesOpen, parseTableAlert } from "./tableAlert";

describe("table timing", () => {
  it("accepts 10..480 whole minutes, otherwise 60", () => {
    expect(parseTableAlert(45)).toBe(45);
    expect(parseTableAlert("90")).toBe(90);
    for (const bad of [9, 481, 12.5, "x", null, undefined, ""]) expect(parseTableAlert(bad)).toBe(60);
  });
  it("counts from the oldest order on the table", () => {
    const now = Date.parse("2026-12-11T12:00:00Z");
    expect(minutesOpen(["2026-12-11T11:15:00Z", "2026-12-11T11:50:00Z"], now)).toBe(45);
    expect(minutesOpen([null, undefined], now)).toBeNull();
    expect(minutesOpen(["2026-12-11T12:05:00Z"], now)).toBe(0); // a clock a little behind never shows a negative
  });
});
