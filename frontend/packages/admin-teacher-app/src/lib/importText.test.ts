import { describe, expect, it } from "vitest";
import { describeError, sniffCsv } from "./importText";

describe("importText", () => {
  it("turns machine reasons into sentences", () => {
    expect(describeError({ field: "date_of_birth", reason: "unparseable_date" })).toBe("Date of birth is not a date we can read (use 2026-03-31 or 31/03/2026)");
    expect(describeError({ field: "class_level", reason: "no_matching_class_level" })).toBe("Class does not match any class level in Setup");
  });
  it("explains what is accepted for sex and relationship", () => {
    expect(describeError({ field: "sex", reason: "unrecognised_value" })).toContain("M, F, male or female");
    expect(describeError({ field: "relationship_type", reason: "unrecognised_value" })).toContain("mother, father");
    expect(describeError({ field: "phone", reason: "phone_belongs_to_someone_else" })).toContain("different name");
  });
  it("falls back gracefully for unknown reasons", () => {
    expect(describeError({ field: "weird_field", reason: "some_new_reason" })).toBe("weird field some new reason");
  });
  it("counts data rows, ignoring blank lines and a BOM", () => {
    expect(sniffCsv("﻿a,b\r\n1,2\r\n\r\n3,4\r\n").rows).toBe(2);
    expect(sniffCsv("a,b\n").rows).toBe(0);
  });
  it("warns when the file is not UTF-8", () => {
    expect(sniffCsv("a\nJos�").warning).toMatch(/UTF-8/);
    expect(sniffCsv("a\nJosé").warning).toBeNull();
  });
});
