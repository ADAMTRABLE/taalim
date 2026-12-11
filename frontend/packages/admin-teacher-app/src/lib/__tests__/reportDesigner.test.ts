import { describe, expect, it } from "vitest";
import { draftProblem, emptyDraft, fromLayout, layoutPayload, moveBlock, toggleIn } from "../reportDesigner";

const blocks = ["subject", "components", "weighted_total", "grade"];

describe("moveBlock", () => {
  it("moves a block earlier or later and keeps the rest in order", () => {
    expect(moveBlock(blocks, "grade", -1)).toEqual(["subject", "components", "grade", "weighted_total"]);
    expect(moveBlock(blocks, "subject", 1)).toEqual(["components", "subject", "weighted_total", "grade"]);
  });
  it("does nothing at the ends or for an unknown block", () => {
    expect(moveBlock(blocks, "subject", -1)).toEqual(blocks);
    expect(moveBlock(blocks, "grade", 1)).toEqual(blocks);
    expect(moveBlock(blocks, "nope", 1)).toEqual(blocks);
  });
});

describe("toggleIn", () => {
  it("adds and removes", () => {
    expect(toggleIn(["a"], "b")).toEqual(["a", "b"]);
    expect(toggleIn(["a", "b"], "a")).toEqual(["b"]);
  });
});

describe("draft", () => {
  it("needs a name and something to show", () => {
    expect(draftProblem({ ...emptyDraft(blocks), name: " " })).toBe("Give the layout a name.");
    expect(draftProblem({ ...emptyDraft(blocks), name: "X", fields: { grade: false } })).toBe("Choose at least one thing to show.");
    expect(draftProblem({ ...emptyDraft(blocks), name: "X" })).toBeNull();
  });
  it("sends only ticked figures and leaves switched-off blocks out of the order", () => {
    const d = { ...emptyDraft(blocks), name: " Visit ", fields: { percentage: true, grade: false, contribution: true } };
    expect(layoutPayload(d, ["grade"])).toMatchObject({ name: "Visit", fields_shown: { percentage: true, contribution: true }, column_order: ["subject", "components", "weighted_total"] });
  });
  it("opens a saved layout with every block listed, saved ones first", () => {
    const d = fromLayout({ id: "1", name: "A", kind: "custom", set_types: [], fields_shown: { grade: true }, column_order: ["grade", "subject"], is_active: true }, blocks);
    expect(d.order).toEqual(["grade", "subject", "components", "weighted_total"]);
  });
});
