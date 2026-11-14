import { describe, expect, it } from "vitest";
import { activeParams, emptyFilters, filtersFromParams, sameParams } from "./jobFilters";

describe("job filters", () => {
  it("keeps only known, filled-in keys", () => {
    const filters = filtersFromParams({ status: "overdue", has_due_date: "false", job: "12", amount_min: 100, search: "" });
    expect(activeParams(filters)).toEqual({ status: "overdue", has_due_date: "false", amount_min: "100" });
  });

  it("has no active params when empty", () => {
    expect(activeParams(emptyFilters)).toEqual({});
  });

  it("compares saved views regardless of key order, types and empty values", () => {
    expect(sameParams({ status: "open", amount_min: "100" }, { amount_min: 100, status: "open", search: "" })).toBe(true);
    expect(sameParams({ status: "open" }, { status: "open", contract_type: "fixed" })).toBe(false);
  });
});
