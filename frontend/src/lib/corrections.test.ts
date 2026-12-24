import { describe, expect, it } from "vitest";
import type { CheckOut, FieldOut } from "../api/types";
import { correctionRows, parseCorrection } from "./corrections";

const field = (path: string, value: unknown): FieldOut => ({
  id: path,
  path,
  value,
  confidence: 0.97,
  page: 1,
  box: null,
  quote: `${path} ${value}`,
  ocr_confidence: null,
  source: "rules",
  checks: ["arithmetic.total"],
});

const arithmetic: CheckOut = {
  name: "arithmetic.total",
  kind: "arithmetic",
  status: "fail",
  blocking: true,
  message: "2,400.00 + 192.00 = 2,592.00, but total is 2,952.00",
  reason: "arithmetic",
  field_paths: ["subtotal", "tax", "total"],
  expected: 2592,
};

describe("review corrections", () => {
  it("offers every field the failed check names, and pre-fills the computed one", () => {
    const rows = correctionRows([arithmetic], [field("subtotal", 2400), field("tax", 192), field("total", 2952)]);
    expect(rows.map((r) => r.path)).toEqual(["subtotal", "tax", "total"]);
    expect(rows[2]).toMatchObject({ current: "2952", initial: "2592", expected: "2592" });
    expect(rows[0]).toMatchObject({ current: "2400", initial: "2400", expected: null });
  });

  it("turns typed text back into the original kind of value", () => {
    expect(parseCorrection("2,592.00", 2952)).toBe(2592);
    expect(parseCorrection("ALD-5521", "ALD-5512")).toBe("ALD-5521");
    expect(parseCorrection("", "x")).toBeNull();
    expect(parseCorrection("yes", false)).toBe(true);
    expect(parseCorrection("120.50", null)).toBe(120.5);
  });
});
