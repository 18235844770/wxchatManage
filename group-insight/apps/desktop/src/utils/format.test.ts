import { describe, expect, it } from "vitest";
import { highlight, toHalfOpen } from "./format";

describe("dates", () => {
  it("turns an inclusive range into a half-open range", () => {
    expect(toHalfOpen("2026-01-05", "2026-01-07")).toEqual({ start: "2026-01-05", end: "2026-01-08" });
  });
});

describe("highlight", () => {
  it("splits matched text without using html", () => {
    expect(highlight("记得带水 🙂", "🙂")).toEqual([
      { text: "记得带水 ", hit: false },
      { text: "🙂", hit: true },
    ]);
  });
});
