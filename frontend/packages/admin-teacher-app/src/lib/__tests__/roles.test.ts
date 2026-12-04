import { describe, expect, it } from "vitest";
import { DOCUMENT_ROLES, INVENTORY_ROLES, LIBRARY_ROLES, MODULE_SWITCH_ROLES, TRANSPORT_ROLES, WELFARE_ROLES, canSee } from "../roles";

describe("Phase 11 role visibility", () => {
  it("welfare is hidden from people who can never have a pupil in their care", () => {
    for (const r of ["bursar", "registrar", "deputy_head_teacher", "librarian"]) expect(canSee(r, WELFARE_ROLES)).toBe(false);
    for (const r of ["school_admin", "head_teacher", "class_teacher", "teacher", "other_staff"]) expect(canSee(r, WELFARE_ROLES)).toBe(true);
  });
  it("documents: admin and head teacher only", () => {
    expect(canSee("head_teacher", DOCUMENT_ROLES)).toBe(true);
    expect(canSee("teacher", DOCUMENT_ROLES)).toBe(false);
  });
  it("each optional module belongs to the administrator plus its own officer", () => {
    expect(canSee("librarian", LIBRARY_ROLES)).toBe(true);
    expect(canSee("librarian", INVENTORY_ROLES)).toBe(false);
    expect(canSee("store_officer", INVENTORY_ROLES)).toBe(true);
    expect(canSee("store_officer", LIBRARY_ROLES)).toBe(false);
    expect(canSee("head_teacher", TRANSPORT_ROLES)).toBe(false);
  });
  it("only the school administrator switches modules", () => {
    expect(canSee("school_admin", MODULE_SWITCH_ROLES)).toBe(true);
    expect(canSee("head_teacher", MODULE_SWITCH_ROLES)).toBe(false);
  });
});
