import { describe, expect, it } from "vitest";
import { assignedSet, bulkBody, describePreview, missingChoice, missingIn, pairKey } from "../subjectAssignment";

const choice = { subjects: ["maths", "english"], classes: ["p1", "p2"] };

describe("bulkBody", () => {
  it("sends one subject to all classes as a flag, so later classes are included", () => {
    expect(bulkBody("subject_all_classes", choice, "y1", false)).toEqual({ academic_year: "y1", dry_run: false, subjects: ["maths"], all_class_levels: true });
  });
  it("sends all subjects to one class", () => {
    expect(bulkBody("all_subjects_class", choice, "y1", true)).toEqual({ academic_year: "y1", dry_run: true, class_levels: ["p1"], all_subjects: true });
  });
  it("sends all to all with no lists", () => {
    expect(bulkBody("all_all", { subjects: [], classes: [] }, "y1", false)).toEqual({ academic_year: "y1", dry_run: false, all_subjects: true, all_class_levels: true });
  });
  it("sends the chosen subjects and classes for a custom assignment", () => {
    expect(bulkBody("custom", choice, "y1", false)).toEqual({ academic_year: "y1", dry_run: false, subjects: ["maths", "english"], class_levels: ["p1", "p2"] });
  });
});

describe("missingChoice", () => {
  it("asks for what the mode needs", () => {
    expect(missingChoice("all_all", { subjects: [], classes: [] })).toBeNull();
    expect(missingChoice("subject_all_classes", { subjects: [], classes: [] })).toBe("Choose a subject.");
    expect(missingChoice("all_subjects_class", { subjects: [], classes: [] })).toBe("Choose a class.");
    expect(missingChoice("custom", { subjects: ["a"], classes: [] })).toBe("Choose a class.");
    expect(missingChoice("custom", choice)).toBeNull();
  });
});

describe("describePreview", () => {
  it("says what will be added and that existing ones stay", () => {
    expect(describePreview("assign", { created: 5, already_assigned: 2 })).toBe("Will add 5 assignments; 2 already exist and stay as they are.");
    expect(describePreview("assign", { created: 0, already_assigned: 4 })).toBe("Nothing to add: all 4 are already assigned.");
    expect(describePreview("assign", { created: 1, already_assigned: 0 })).toBe("Will add 1 assignment.");
  });
  it("says what will be removed and that marks are kept", () => {
    expect(describePreview("remove", { removed: 3, assessments_kept: 2 })).toBe("Will remove 3 assignments. 2 assessments already made for them stay, with their marks.");
    expect(describePreview("remove", { removed: 0 })).toBe("Nothing to remove: none of these are assigned.");
  });
});

describe("matrix helpers", () => {
  it("finds what is already assigned and what a row or column still needs", () => {
    const set = assignedSet([["p1", "maths"], ["p1", "english"], ["p2", "maths"]]);
    expect(set.has(pairKey("p1", "maths"))).toBe(true);
    expect(set.has(pairKey("p2", "english"))).toBe(false);
    expect(missingIn(["maths", "english"], (s) => set.has(pairKey("p2", s)))).toEqual(["english"]);
  });
});
