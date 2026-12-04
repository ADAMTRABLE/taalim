import { describe, expect, it } from "vitest";
import { formatUGX, parseUGX } from "../money";

describe("money", () => {
  it("formats whole shillings with thousands separators", () => {
    expect(formatUGX(1200000)).toBe("UGX 1,200,000");
    expect(formatUGX(0)).toBe("UGX 0");
    expect(formatUGX(-5000)).toBe("-UGX 5,000");
  });
  it("shows a dash for missing values", () => {
    expect(formatUGX(null)).toBe("—");
    expect(formatUGX(undefined)).toBe("—");
  });
  it("parses typed amounts, tolerating commas and spaces", () => {
    expect(parseUGX("1,200,000")).toBe(1200000);
    expect(parseUGX(" 50000 ")).toBe(50000);
  });
  it("rejects decimals, zero, negatives and junk", () => {
    for (const bad of ["", "0", "-5", "12.5", "abc", "1e6"]) expect(parseUGX(bad)).toBeNull();
  });
});
