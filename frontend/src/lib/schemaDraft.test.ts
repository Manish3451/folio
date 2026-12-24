import { describe, expect, it } from "vitest";
import type { FieldSpec } from "../api/types";
import { blankField, localProblems, moveField, splitList } from "./schemaDraft";

const f = (name: string, extra: Partial<FieldSpec> = {}): FieldSpec => ({ ...blankField([]), name, ...extra });

describe("schema editor helpers", () => {
  it("reorders without touching the original", () => {
    const fields = [f("a"), f("b"), f("c")];
    expect(moveField(fields, 0, 1).map((x) => x.name)).toEqual(["b", "a", "c"]);
    expect(moveField(fields, 0, -1)).toBe(fields);
    expect(fields.map((x) => x.name)).toEqual(["a", "b", "c"]);
  });

  it("finds problems the server would refuse", () => {
    expect(localProblems([f("total"), f("total")])).toEqual(["total: the name is used twice"]);
    expect(localProblems([f("Total Due")])).toEqual(["Total Due: use lower case letters, digits and _ only"]);
    expect(localProblems([f("status", { type: "enum" })])).toEqual(["status: an enum needs at least one value"]);
    expect(localProblems([f("line_items", { type: "table", columns: [f("bad name")] })])).toEqual([
      "line_items.bad name: use lower case letters, digits and _ only",
    ]);
  });

  it("splits comma lists and picks a free default name", () => {
    expect(splitList(" total, amount due ,,")).toEqual(["total", "amount due"]);
    expect(blankField([f("field_1")]).name).toBe("field_2");
  });
});
