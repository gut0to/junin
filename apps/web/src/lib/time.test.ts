import { describe, expect, it } from "vitest";

import { addDays, daysInMonth, dueLabel, formatDay, startOfWeek, todayIn, utcToZoned, zonedToUtcIso } from "./time";

describe("timezone conversion", () => {
  it("converts São Paulo wall clock to UTC (UTC-3, no DST)", () => {
    expect(zonedToUtcIso("2026-12-02", "09:00", "America/Sao_Paulo")).toBe("2026-12-02T12:00:00.000Z");
  });

  it("round-trips through the zone independently of the device timezone", () => {
    const iso = zonedToUtcIso("2026-03-08", "02:30", "America/New_York"); // DST gap day
    const back = utcToZoned(iso, "America/New_York");
    expect(back.day).toBe("2026-03-08");
    expect(back.time).toBe("03:30"); // non-existent 02:30 moves forward
    expect(utcToZoned("2026-12-02T02:30:00Z", "America/Sao_Paulo")).toEqual({ day: "2026-12-01", time: "23:30" });
  });

  it("handles summer time in another zone", () => {
    expect(zonedToUtcIso("2026-07-01", "12:00", "Europe/Lisbon")).toBe("2026-07-01T11:00:00.000Z");
    expect(zonedToUtcIso("2026-12-01", "12:00", "Europe/Lisbon")).toBe("2026-12-01T12:00:00.000Z");
  });

  it("rejects invalid input", () => {
    expect(() => zonedToUtcIso("", "09:00", "UTC")).toThrow();
  });

  it("computes today in the workspace zone", () => {
    expect(todayIn("America/Sao_Paulo", new Date("2026-12-03T01:00:00Z"))).toBe("2026-12-02");
  });
});

describe("calendar helpers", () => {
  it("adds days across month boundaries", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
  });
  it("finds the Monday of the week", () => {
    expect(startOfWeek("2026-12-06")).toBe("2026-11-30"); // Sunday -> previous Monday
    expect(startOfWeek("2026-11-30")).toBe("2026-11-30");
  });
  it("counts days in month", () => {
    expect(daysInMonth("2028-02-10")).toBe(29);
    expect(daysInMonth("2026-04-01")).toBe(30);
  });
  it("formats a calendar date without shifting it", () => {
    expect(formatDay("2026-12-01")).toMatch(/01/);
  });
  it("prefers datetime over date for due labels", () => {
    expect(dueLabel({ due_date: "2026-12-01" }, "America/Sao_Paulo")).toMatch(/01/);
    expect(dueLabel({ due_at: "2026-12-01T15:00:00Z" }, "America/Sao_Paulo")).toMatch(/12:00/);
    expect(dueLabel({}, "UTC")).toBe("");
  });
});
