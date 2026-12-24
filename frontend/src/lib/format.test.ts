import { describe, expect, it } from "vitest";
import { formatDate, formatDay, formatMoney, formatPercent, formatSeconds, formatValue, relativeTime, waitingFor } from "./format";

describe("money", () => {
  it("formats dollars with thousands and cents", () => {
    expect(formatMoney(1690.2)).toBe("$1,690.20");
    expect(formatMoney(-12)).toBe("-$12.00");
    expect(formatMoney(2592, { currency: "EUR" })).toBe("2,592.00 EUR");
  });
  it("keeps tiny per-document costs readable", () => {
    expect(formatMoney(0.006, { precise: true })).toBe("$0.006");
    expect(formatMoney(0)).toBe("$0.00");
  });
  it("shows a dash for missing values", () => {
    expect(formatMoney(null)).toBe("–");
    expect(formatPercent(undefined)).toBe("–");
  });
});

describe("dates", () => {
  it("does not shift date-only strings by time zone", () => {
    expect(formatDate("2026-12-02")).toBe("02 Dec 2026");
    expect(formatDay("2026-12-11")).toBe("11 Dec");
  });
  it("describes how long ago", () => {
    const now = new Date("2026-12-24T12:00:00Z");
    expect(relativeTime("2026-12-24T11:59:40Z", now)).toBe("just now");
    expect(relativeTime("2026-12-24T11:56:00Z", now)).toBe("4 min ago");
    expect(relativeTime("2026-12-24T10:00:00Z", now)).toBe("2 h ago");
    expect(relativeTime("2026-12-23T11:00:00Z", now)).toBe("yesterday");
    expect(relativeTime("2026-12-20T12:00:00Z", now)).toBe("4 days ago");
    expect(waitingFor("2026-12-24T11:56:00Z", now)).toBe("4 min");
  });
});

describe("numbers and values", () => {
  it("formats shares and seconds", () => {
    expect(formatPercent(0.814)).toBe("81.4%");
    expect(formatSeconds(0.31)).toBe("0.3 s");
    expect(formatSeconds(14.2)).toBe("14 s");
    expect(formatSeconds(95)).toBe("1 min 35 s");
  });
  it("prints any extracted value", () => {
    expect(formatValue(null)).toBe("");
    expect(formatValue(2592)).toBe("2592");
    expect(formatValue({ a: 1 })).toBe('{"a":1}');
  });
});
