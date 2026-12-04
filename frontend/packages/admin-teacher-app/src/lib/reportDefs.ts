import { api } from "./apiClient";
import { unwrap } from "./queries/util";
import { ACADEMIC_REPORT_ROLES, ADMIN_REPORT_ROLES, ATTENDANCE_REPORT_ROLES, FINANCE_REPORT_ROLES } from "./roles";

export type ParamKey = "term" | "class" | "subject" | "date" | "range" | "pupil" | "status";
export interface Params {
  term: string; stream?: string; classLevel?: string; subject: string; date: string;
  start: string; end: string; pupil: string; status: string;
}
export type ColKind = "text" | "num" | "ugx" | "pct" | "date" | "title";
export interface Col { key: string; label: string; kind?: ColKind }
type Row = Record<string, unknown>;
export interface ReportResult { rows: Row[]; summary?: string }

export interface ReportDef {
  key: string; label: string; description: string;
  category: "Academic" | "Attendance" | "Finance" | "Administration";
  roles: string[];
  params: ParamKey[];
  /** Params that must be filled before the report can run. */
  required: ParamKey[];
  columns: Col[];
  run: (p: Params) => Promise<ReportResult>;
}

const scope = (p: Params) => ({ stream: p.stream, class_level: p.stream ? undefined : p.classLevel });
const rows = (x: unknown): Row[] => x as Row[];

export const REPORTS: ReportDef[] = [
  {
    key: "class-results", label: "Class results", category: "Academic", roles: ACADEMIC_REPORT_ROLES,
    description: "Every pupil's final score, grade and position, by subject.",
    params: ["term", "class"], required: ["term"],
    columns: [{ key: "pupil", label: "Pupil" }, { key: "subject", label: "Subject" }, { key: "final_score", label: "Final", kind: "num" }, { key: "grade_label", label: "Grade" }, { key: "class_position", label: "Position", kind: "num" }, { key: "is_locked", label: "Locked" }],
    run: async (p) => ({ rows: rows(await unwrap(api.GET("/api/v1/reports/academic/class-results/", { params: { query: { term: p.term, ...scope(p) } } }))).map((r) => ({ ...r, is_locked: r.is_locked ? "Yes" : "No" })) }),
  },
  {
    key: "subject-performance", label: "Subject performance", category: "Academic", roles: ACADEMIC_REPORT_ROLES,
    description: "Average, highest, lowest and pass rate for one subject.",
    params: ["term", "subject"], required: ["term", "subject"],
    columns: [{ key: "subject", label: "Subject" }, { key: "term", label: "Term" }, { key: "pupil_count", label: "Pupils", kind: "num" }, { key: "average_score", label: "Average", kind: "num" }, { key: "highest_score", label: "Highest", kind: "num" }, { key: "lowest_score", label: "Lowest", kind: "num" }, { key: "pass_rate_percent", label: "Pass rate", kind: "pct" }],
    run: async (p) => ({ rows: [(await unwrap(api.GET("/api/v1/reports/academic/subject-performance/", { params: { query: { term: p.term, subject: p.subject } } }))) as Row] }),
  },
  {
    key: "pupil-performance", label: "Pupil progress", category: "Academic", roles: ACADEMIC_REPORT_ROLES,
    description: "One pupil's results across terms and subjects.",
    params: ["pupil"], required: ["pupil"],
    columns: [{ key: "academic_year", label: "Year" }, { key: "term", label: "Term" }, { key: "subject", label: "Subject" }, { key: "final_score", label: "Final", kind: "num" }, { key: "grade_label", label: "Grade" }, { key: "class_position", label: "Position", kind: "num" }],
    run: async (p) => ({ rows: rows(await unwrap(api.GET("/api/v1/reports/academic/pupils/{pupil_id}/performance/", { params: { path: { pupil_id: p.pupil } } }))) }),
  },
  {
    key: "attendance-daily", label: "Daily attendance", category: "Attendance", roles: ATTENDANCE_REPORT_ROLES,
    description: "Who was present, absent, late or excused on one day.",
    params: ["date", "class"], required: ["date"],
    columns: [{ key: "pupil", label: "Pupil" }, { key: "status", label: "Status" }],
    run: async (p) => {
      const d = await unwrap(api.GET("/api/v1/reports/attendance/daily/", { params: { query: { date: p.date, ...scope(p) } } }));
      const c = d.counts as Record<string, number>;
      return { rows: d.records as unknown as Row[], summary: ["present", "absent", "late", "excused"].map((s) => `${s[0].toUpperCase()}${s.slice(1)} ${c[s] ?? 0}`).join(" · ") };
    },
  },
  {
    key: "attendance-summary", label: "Attendance over a period", category: "Attendance", roles: ATTENDANCE_REPORT_ROLES,
    description: "Each pupil's attendance percentage between two dates.",
    params: ["range", "class"], required: ["range"],
    columns: [{ key: "pupil", label: "Pupil" }, { key: "days_recorded", label: "Days recorded", kind: "num" }, { key: "days_present", label: "Days present", kind: "num" }, { key: "attendance_percent", label: "Attendance", kind: "pct" }],
    run: async (p) => ({ rows: rows(await unwrap(api.GET("/api/v1/reports/attendance/summary/", { params: { query: { start_date: p.start, end_date: p.end, ...scope(p) } } }))) }),
  },
  {
    key: "fee-collection", label: "Fee collection summary", category: "Finance", roles: FINANCE_REPORT_ROLES,
    description: "Invoiced vs collected for a term.",
    params: ["term"], required: ["term"],
    columns: [{ key: "term", label: "Term" }, { key: "invoice_count", label: "Invoices", kind: "num" }, { key: "total_invoiced_minor_units", label: "Invoiced", kind: "ugx" }, { key: "total_collected_minor_units", label: "Collected", kind: "ugx" }, { key: "collection_rate_percent", label: "Collection rate", kind: "pct" }],
    run: async (p) => ({ rows: [(await unwrap(api.GET("/api/v1/reports/finance/collection-summary/", { params: { query: { term: p.term } } }))) as Row] }),
  },
  {
    key: "outstanding", label: "Outstanding fees", category: "Finance", roles: FINANCE_REPORT_ROLES,
    description: "Pupils who still owe fees, largest balance first.",
    params: ["term"], required: [],
    columns: [{ key: "pupil", label: "Pupil" }, { key: "outstanding_minor_units", label: "Outstanding", kind: "ugx" }],
    run: async (p) => ({ rows: rows(await unwrap(api.GET("/api/v1/reports/finance/outstanding/", { params: { query: { term: p.term || undefined } } }))) }),
  },
  {
    key: "payment-methods", label: "Payment methods", category: "Finance", roles: FINANCE_REPORT_ROLES,
    description: "Confirmed collections split by cash, bank and mobile money.",
    params: ["term"], required: ["term"],
    columns: [{ key: "method", label: "Method" }, { key: "count", label: "Payments", kind: "num" }, { key: "total", label: "Total", kind: "ugx" }],
    run: async (p) => ({ rows: rows(await unwrap(api.GET("/api/v1/reports/finance/payment-methods/", { params: { query: { term: p.term } } }))).map((r) => ({ ...r, method: String(r.method).replace(/_/g, " ") })) }),
  },
  {
    key: "daily-collections", label: "Daily collections", category: "Finance", roles: FINANCE_REPORT_ROLES,
    description: "Total confirmed collections for one day.",
    params: ["date"], required: ["date"],
    columns: [{ key: "date", label: "Date", kind: "date" }, { key: "payment_count", label: "Payments", kind: "num" }, { key: "total_collected_minor_units", label: "Collected", kind: "ugx" }],
    run: async (p) => ({ rows: [(await unwrap(api.GET("/api/v1/reports/finance/daily-collections/", { params: { query: { date: p.date } } }))) as Row] }),
  },
  {
    key: "payment-history", label: "Pupil payment history", category: "Finance", roles: FINANCE_REPORT_ROLES,
    description: "Every payment recorded for one pupil.",
    params: ["pupil"], required: ["pupil"],
    columns: [{ key: "receipt_number", label: "Receipt" }, { key: "paid_at", label: "Paid", kind: "date" }, { key: "method", label: "Method" }, { key: "amount_minor_units", label: "Amount", kind: "ugx" }, { key: "status", label: "Status" }],
    run: async (p) => ({ rows: rows(await unwrap(api.GET("/api/v1/reports/finance/pupils/{pupil_id}/payment-history/", { params: { path: { pupil_id: p.pupil } } }))).map((r) => ({ ...r, method: String(r.method).replace(/_/g, " ") })) }),
  },
  {
    key: "pupil-register", label: "Pupil register", category: "Administration", roles: ADMIN_REPORT_ROLES,
    description: "All actively enrolled pupils, optionally for one class.",
    params: ["class"], required: [],
    columns: [{ key: "admission_number", label: "Adm. No." }, { key: "pupil", label: "Pupil" }, { key: "class_level", label: "Class" }, { key: "stream", label: "Stream" }],
    run: async (p) => ({ rows: rows(await unwrap(api.GET("/api/v1/reports/admin/pupil-register/", { params: { query: scope(p) } }))) }),
  },
  {
    key: "staff-register", label: "Staff register", category: "Administration", roles: ADMIN_REPORT_ROLES,
    description: "All staff with role and employment status.",
    params: [], required: [],
    columns: [{ key: "staff_number", label: "Staff No." }, { key: "staff", label: "Name" }, { key: "role", label: "Role" }, { key: "job_title", label: "Job title" }, { key: "employment_status", label: "Status" }],
    run: async () => ({ rows: rows(await unwrap(api.GET("/api/v1/reports/admin/staff-register/", {}))).map((r) => ({ ...r, role: String(r.role).replace(/_/g, " ") })) }),
  },
  {
    key: "transfers", label: "Transfers", category: "Administration", roles: ADMIN_REPORT_ROLES,
    description: "Pupils who transferred in or out, optionally within a date range.",
    params: ["range"], required: [],
    columns: [{ key: "transfer_date", label: "Date", kind: "date" }, { key: "pupil", label: "Pupil" }, { key: "transfer_type", label: "Type" }, { key: "destination_school_name", label: "School" }, { key: "reason", label: "Reason" }],
    run: async (p) => ({ rows: rows(await unwrap(api.GET("/api/v1/reports/admin/transfers/", { params: { query: { start_date: p.start || undefined, end_date: p.end || undefined } } }))) }),
  },
  {
    key: "admissions", label: "Admissions", category: "Administration", roles: ADMIN_REPORT_ROLES,
    description: "Admission applications and their decisions.",
    params: ["status"], required: [],
    columns: [{ key: "prospective_pupil_name", label: "Applicant" }, { key: "desired_class_level", label: "Class" }, { key: "status", label: "Status" }, { key: "decision_date", label: "Decided", kind: "date" }],
    run: async (p) => ({ rows: rows(await unwrap(api.GET("/api/v1/reports/admin/admissions/", { params: { query: { status: p.status || undefined } } }))) }),
  },
];
