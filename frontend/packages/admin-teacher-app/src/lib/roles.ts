/**
 * Mirrors backend apps/reporting/permissions.py. This only decides what to
 * SHOW (hide links/panels a role can't use); the backend enforces access on
 * every request regardless. Unknown roles (custom roles) are treated as
 * "maybe" and shown, since their grants aren't in the token.
 */
const ADMIN = ["school_admin", "head_teacher"];
export const ACADEMIC_REPORT_ROLES = [...ADMIN, "deputy_head_teacher", "teacher", "class_teacher"];
export const ATTENDANCE_REPORT_ROLES = ACADEMIC_REPORT_ROLES;
export const FINANCE_REPORT_ROLES = [...ADMIN, "bursar"];
export const ADMIN_REPORT_ROLES = [...ADMIN, "registrar"];
export const COMMUNICATION_ROLES = [...ADMIN, "deputy_head_teacher", "teacher", "class_teacher", "bursar", "registrar"];
// Mirrors the backend: upload needs pupils.create (admin, registrar); approving the commit needs pupils.approve (admin, head teacher).
export const IMPORT_UPLOAD_ROLES = ["school_admin", "registrar"];
export const IMPORT_COMMIT_ROLES = ["school_admin", "head_teacher"];
export const IMPORT_ROLES = [...new Set([...IMPORT_UPLOAD_ROLES, ...IMPORT_COMMIT_ROLES])];
// Welfare is need-to-know: the backend shows each person only the pupils they are responsible for
// (everyone's own class, plus anyone named on a medical record). Deputy heads, bursars and registrars
// have no such pupils, so the link is hidden for them. other_staff covers e.g. a school nurse.
export const WELFARE_ROLES = [...ADMIN, "teacher", "class_teacher", "other_staff"];
// Head teachers can view documents; only the School Admin adds or deletes.
export const DOCUMENT_ROLES = [...ADMIN];
export const DOCUMENT_MANAGE_ROLES = ["school_admin"];
// Optional modules: each is for the administrator plus the one role that runs it.
export const TRANSPORT_ROLES = ["school_admin"];
export const LIBRARY_ROLES = ["school_admin", "librarian"];
export const LIBRARY_DELETE_ROLES = ["school_admin"];
export const INVENTORY_ROLES = ["school_admin", "store_officer"];
export const INVENTORY_DELETE_ROLES = ["school_admin"];
export const MODULE_SWITCH_ROLES = ["school_admin"];
const KNOWN = new Set([...ACADEMIC_REPORT_ROLES, ...FINANCE_REPORT_ROLES, ...ADMIN_REPORT_ROLES, "librarian", "store_officer", "other_staff", "platform_super_admin"]);

export function canSee(role: string | undefined, allowed: string[]): boolean {
  if (!role) return false;
  if (!KNOWN.has(role)) return true;
  return allowed.includes(role);
}

export const ANY_REPORT_ROLES = [...new Set([...ACADEMIC_REPORT_ROLES, ...FINANCE_REPORT_ROLES, ...ADMIN_REPORT_ROLES])];

// Teachers can print published report cards; only the head teacher or administrator publishes them (assessments.approve).
export const REPORT_CARD_PUBLISH_ROLES = [...ADMIN];

// Branding of receipts and report cards: School Admin only (matches the backend).
export const BRANDING_ROLES = ["school_admin"];

// Exam setup (assessment kinds, exam sessions, moderation): head teacher and administrator (assessments.approve).
export const EXAM_SETUP_ROLES = [...ADMIN];

// Staff register and teaching assignments: backend needs staff.view (admin, head, deputy).
export const STAFF_ROLES = [...ADMIN, "deputy_head_teacher"];
// "My classes" is for people who teach.
export const TEACHING_ROLES = ["teacher", "class_teacher", "head_teacher", "deputy_head_teacher"];

/** Admissions: who can take applications, offer places and admit pupils. */
export const ADMISSION_ROLES = ["school_admin", "registrar"];
