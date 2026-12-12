import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useAuthStore } from "../../lib/authStore";
import { decodeJwtClaims } from "../../lib/jwt";
import { exitSchool, supportClaims } from "../../lib/supportSession";
import {
  ACADEMIC_REPORT_ROLES, ANY_REPORT_ROLES, COMMUNICATION_ROLES, DOCUMENT_ROLES, FINANCE_REPORT_ROLES, IMPORT_ROLES, INVENTORY_ROLES, LIBRARY_ROLES,
  ADMISSION_ROLES, ADMIN_AREA_ROLES, BRANDING_ROLES, EXAM_SETUP_ROLES, STAFF_ROLES, MODULE_SWITCH_ROLES, TRANSPORT_ROLES, WELFARE_ROLES, canSee,
  PUPIL_LIST_ROLES, SCHOOL_OFFICE_ROLES, SETUP_ROLES, SETUP_WATCH_ROLES, APPROVAL_ROLES,
} from "../../lib/roles";
import { SetupBanner } from "./SetupBanner";
import { useFeatures, type ModuleKey } from "../../lib/queries/modules";

interface NavItem { to: string; label: string; roles?: string[]; module?: ModuleKey }
interface NavGroup { label: string; items: NavItem[] }

// `roles` only hides links a role can't use; the backend enforces access either way.
// Classroom teachers work through "My classes" (their pupils, attendance, marks and timetable start there).
const groups: NavGroup[] = [
  { label: "Dashboard", items: [{ to: "/", label: "Dashboard" }] },
  { label: "My classes", items: [{ to: "/my-classes", label: "My classes", roles: ["teacher", "class_teacher"] }] },
  {
    label: "People",
    items: [
      { to: "/pupils", label: "Pupils", roles: PUPIL_LIST_ROLES },
      { to: "/admissions", label: "Admissions", roles: ADMISSION_ROLES },
      { to: "/parent-requests", label: "Parent requests", roles: ADMISSION_ROLES },
      { to: "/staff", label: "Staff", roles: STAFF_ROLES },
      { to: "/teaching", label: "Teaching assignments", roles: STAFF_ROLES },
      { to: "/welfare", label: "Welfare", roles: WELFARE_ROLES },
      { to: "/documents", label: "Documents", roles: DOCUMENT_ROLES },
    ],
  },
  {
    label: "Academics",
    items: [
      { to: "/attendance", label: "Attendance", roles: SCHOOL_OFFICE_ROLES },
      { to: "/marks", label: "Marks", roles: SCHOOL_OFFICE_ROLES },
      { to: "/timetable", label: "Timetable", roles: SCHOOL_OFFICE_ROLES },
      { to: "/exams", label: "Exam setup", roles: EXAM_SETUP_ROLES },
      { to: "/grading", label: "Grading", roles: BRANDING_ROLES },
      { to: "/result-schemes", label: "Term results setup", roles: EXAM_SETUP_ROLES },
      { to: "/report-designer", label: "Report designer", roles: EXAM_SETUP_ROLES },
      { to: "/approvals", label: "Approvals", roles: APPROVAL_ROLES },
      { to: "/remarks", label: "Report comments", roles: ACADEMIC_REPORT_ROLES },
      { to: "/remark-requests", label: "Re-mark requests", roles: ACADEMIC_REPORT_ROLES },
      { to: "/results-reports", label: "Results reports", roles: ACADEMIC_REPORT_ROLES },
      { to: "/report-cards", label: "Report cards", roles: ACADEMIC_REPORT_ROLES },
      { to: "/analysis", label: "Results analysis", roles: ACADEMIC_REPORT_ROLES },
      { to: "/annual", label: "Year-end results", roles: EXAM_SETUP_ROLES },
    ],
  },
  {
    label: "Money",
    items: [
      { to: "/finance", label: "Bursar's desk", roles: FINANCE_REPORT_ROLES },
      { to: "/fees", label: "Fees and payments", roles: FINANCE_REPORT_ROLES },
    ],
  },
  { label: "Platform", items: [{ to: "/platform", label: "Roles and approvals", roles: ["platform_super_admin"] }] },
  { label: "Reports", items: [{ to: "/reports", label: "Reports", roles: ANY_REPORT_ROLES }] },
  { label: "Messages", items: [{ to: "/messages", label: "Messages", roles: COMMUNICATION_ROLES }, { to: "/parent-comments", label: "Parent comments", roles: COMMUNICATION_ROLES }] },
  {
    label: "School",
    items: [
      { to: "/setup-checklist", label: "Setup checklist", roles: SETUP_WATCH_ROLES },
      { to: "/setup", label: "Setup", roles: SETUP_ROLES },
      { to: "/import", label: "Import", roles: IMPORT_ROLES },
      { to: "/branding", label: "Letterhead", roles: BRANDING_ROLES },
      { to: "/modules", label: "Modules", roles: MODULE_SWITCH_ROLES },
      // Optional modules only appear once the school has switched them on (see Modules).
      { to: "/transport", label: "Transport", roles: TRANSPORT_ROLES, module: "transport" },
      { to: "/library", label: "Library", roles: LIBRARY_ROLES, module: "library" },
      { to: "/inventory", label: "Inventory", roles: INVENTORY_ROLES, module: "inventory" },
      { to: "/admin", label: "Administration", roles: ADMIN_AREA_ROLES },
    ],
  },
];

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `text-sm pb-1 border-b-2 transition-colors ${isActive ? "border-marigold text-manila" : "border-transparent text-manila/70 hover:text-manila"}`;

function GroupMenu({ group, items }: { group: NavGroup; items: NavItem[] }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  const active = items.some((i) => (i.to === "/" ? pathname === "/" : pathname.startsWith(i.to)));
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);
  return (
    <div ref={ref} className="relative">
      <button
        type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        className={`text-sm pb-1 border-b-2 transition-colors ${active ? "border-marigold text-manila" : "border-transparent text-manila/70 hover:text-manila"}`}
      >
        {group.label} <span aria-hidden className="text-xs">▾</span>
      </button>
      {open && (
        <ul role="menu" aria-label={group.label} className="absolute left-0 top-full mt-2 z-30 min-w-[13rem] bg-manila text-ink shadow-lg border border-ink/10 rounded-sm py-1">
          {items.map((i) => (
            <li key={i.to} role="none">
              <NavLink role="menuitem" to={i.to} className={({ isActive }) => `block px-4 py-2 text-sm hover:bg-ink/5 ${isActive ? "font-semibold text-chalkboard" : ""}`}>
                {i.label}
              </NavLink>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const logout = useAuthStore((s) => s.logout);
  const tokens = useAuthStore((s) => s.tokens);
  const claims = tokens ? decodeJwtClaims(tokens.access) : null;
  const role = claims?.role;
  const support = supportClaims(tokens?.access);
  const navigate = useNavigate();
  // The platform administrator signed in without opening a school belongs to no school: only the platform area applies.
  const platformOnly = role === "platform_super_admin" && !claims?.school_id;
  const features = useFeatures();

  const visible = (item: NavItem) =>
    platformOnly
      ? !!item.roles?.includes("platform_super_admin")
      : (!item.module || features.data?.[item.module] === true) && (!item.roles || role === "platform_super_admin" || canSee(role, item.roles));

  return (
    <div className="min-h-screen bg-manila">
      <header className="bg-chalkboard text-manila px-4 sm:px-8 py-4 flex items-start justify-between gap-6">
        <div className="flex items-start gap-8 min-w-0">
          <div className="font-data text-xs tracking-[0.2em] uppercase text-marigold-light shrink-0 pt-1">
            School Management System
          </div>
          <nav aria-label="Main" className="flex flex-wrap gap-x-6 gap-y-2">
            {groups.map((g) => {
              const items = g.items.filter(visible);
              if (items.length === 0) return null;
              if (items.length === 1) {
                return <NavLink key={g.label} to={items[0].to} end={items[0].to === "/"} className={linkClass}>{items[0].label}</NavLink>;
              }
              return <GroupMenu key={g.label} group={g} items={items} />;
            })}
          </nav>
        </div>
        <button onClick={logout} className="shrink-0 text-sm text-manila/80 hover:text-manila underline underline-offset-2">
          Sign out
        </button>
      </header>

      {support.active && (
        <div role="status" data-testid="support-banner" className="bg-marigold/90 text-ink px-4 sm:px-8 py-2 text-sm flex flex-wrap items-center justify-between gap-3">
          <span>You are inside <strong>{support.schoolName || "this school"}</strong> as the platform administrator. What you change here is recorded.</span>
          <button
            onClick={() => { exitSchool(); navigate("/platform"); }}
            className="shrink-0 underline underline-offset-2 font-semibold"
          >
            Back to platform
          </button>
        </div>
      )}
      <SetupBanner enabled={canSee(role, SETUP_WATCH_ROLES)} />
      <main className="max-w-5xl mx-auto px-4 sm:px-8 py-12">{children}</main>
    </div>
  );
}
