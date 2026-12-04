import { describe, expect, it } from "vitest";
import { csvCell, toCsv } from "../csv";

describe("csv", () => {
  it("quotes commas, quotes and newlines", () => {
    expect(csvCell('Namuli, "Amina"')).toBe('"Namuli, ""Amina"""');
    expect(csvCell("a\nb")).toBe('"a\nb"');
  });
  it("neutralises spreadsheet formulas in text", () => {
    for (const evil of ["=HYPERLINK(\"x\")", "+1+1", "-2+3", "@SUM(A1)"]) expect(csvCell(evil).startsWith("'")  || csvCell(evil).startsWith("\"'")).toBe(true);
  });
  it("keeps phone numbers intact but still neutralises anything with letters or operators", () => {
    expect(csvCell("+256700000001")).toBe("+256700000001");
    expect(csvCell("+256 700 000 001")).toBe("+256 700 000 001");
    expect(csvCell("+cmd|' /C calc'!A0")).toBe("'+cmd|' /C calc'!A0");
    expect(csvCell("-")).toBe("'-");
    expect(csvCell("=1+1")).toBe("'=1+1");
  });
  it("leaves real negative numbers alone and blanks nulls", () => {
    expect(csvCell(-5000)).toBe("-5000");
    expect(csvCell(null)).toBe("");
    expect(csvCell(undefined)).toBe("");
  });
  it("builds rows with CRLF", () => {
    expect(toCsv(["Name", "Score"], [["Amina", 97], ["Brian", null]])).toBe("Name,Score\r\nAmina,97\r\nBrian,");
  });
});
