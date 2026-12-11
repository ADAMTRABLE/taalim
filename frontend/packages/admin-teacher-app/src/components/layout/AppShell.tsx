import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useAuthStore } from "../../lib/authStore";
import { decodeJwtClaims } from "../../lib/jwt";
import {
  ACADEMIC_REPORT_ROLES, ANY_REPORT_ROLES, COMMUNICATION_ROLES, DOCUMENT_ROLES, FINANCE_REPORT_ROLES, IMPORT_ROLES, INVENTORY_ROLES, LIBRARY_ROLES,
  ADMISSION_ROLES, BRANDING_ROLES, EXAM_SETUP_ROLES, STAFF_ROLES, MODULE_SWITCH_ROLES, TRANSPORT_ROLES, WELFARE_ROLES, canSee,
} from "../../lib/roles";
import { useFeatures, type ModuleKey } from "../../lib/queries/modules";
import { hasPlatformSession, returnToPlatform } from "../../lib/platformSession";

interface NavItem { to: string; label: string; roles?: string[]; module?: ModuleKey }

// `roles` only hides links a role can't use; the backend enforces access either way.
const navItems: NavItem[] = [
  { to: "/", label: "Dashboard" },
  { to: "/pupils", label: "Pupils" },
  { to: "/parent-requests", label: "Parent requests", roles: ADMISSION_ROLES },
  { to: "/finance", label: "Finance", roles: FINANCE_REPORT_ROLES },
  { to: "/admissions", label: "Admissions", roles: ADMISSION_ROLES },
  { to: "/attendance", label: "Attendance" },
  { to: "/marks", label: "Marks" },
  { to: "/timetable", label: "Timetable" },
  { to: "/report-cards", label: "Report cards", roles: ACADEMIC_REPORT_ROLES },
  { to: "/fees", label: "Fees", roles: FINANCE_REPORT_ROLES },
  { to: "/reports", label: "Reports", roles: ANY_REPORT_ROLES },
  { to: "/messages", label: "Messages", roles: COMMUNICATION_ROLES },
  { to: "/import", label: "Import", roles: IMPORT_ROLES },
  { to: "/welfare", label: "Welfare", roles: WELFARE_ROLES },
  { to: "/documents", label: "Documents", roles: DOCUMENT_ROLES },
  // Optional modules only appear once the school has switched them on (see /modules).
  { to: "/transport", label: "Transport", roles: TRANSPORT_ROLES, module: "transport" },
  { to: "/library", label: "Library", roles: LIBRARY_ROLES, module: "library" },
  { to: "/inventory", label: "Inventory", roles: INVENTORY_ROLES, module: "inventory" },
  { to: "/analysis", label: "Results analysis", roles: ACADEMIC_REPORT_ROLES },
  { to: "/remarks", label: "Report comments", roles: ACADEMIC_REPORT_ROLES },
  { to: "/annual", label: "Year-end results", roles: EXAM_SETUP_ROLES },
  { to: "/exams", label: "Exam setup", roles: EXAM_SETUP_ROLES },
  { to: "/grading", label: "Grading", roles: BRANDING_ROLES },
  { to: "/branding", label: "Letterhead", roles: BRANDING_ROLES },
  { to: "/modules", label: "Modules", roles: MODULE_SWITCH_ROLES },
  { to: "/setup", label: "Setup" },
  { to: "/my-classes", label: "My classes", roles: ["teacher", "class_teacher"] },
  { to: "/teaching", label: "Teaching", roles: STAFF_ROLES },
  { to: "/staff", label: "Staff", roles: STAFF_ROLES },
];

// What the Platform Super Administrator sees while no school is open: the platform home, nothing else.
const platformNavItems: NavItem[] = [{ to: "/", label: "Schools" }];

export function AppShell({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  const logout = useAuthStore((s) => s.logout);
  const tokens = useAuthStore((s) => s.tokens);
  const navigate = useNavigate();
  const claims = tokens ? decodeJwtClaims(tokens.access) : null;
  const role = claims?.role;
  const isPlatform = role === "platform_super_admin";
  // The platform administrator working inside one school: the server issues a school token that says so.
  const actingAs = claims?.acting_as_platform_admin === true ? { name: String(claims.acting_school_name ?? "this school"), code: String(claims.acting_school_code ?? "") } : null;
  const features = useFeatures(!isPlatform);
  const items = isPlatform ? platformNavItems : navItems;

  function backToPlatform() {
    if (returnToPlatform()) navigate("/");
    else logout();
  }

  return (
    <div className="min-h-screen bg-manila">
      {actingAs && (
        <div role="status" className="bg-marigold-light text-ink px-8 py-2 text-sm flex flex-wrap items-center justify-between gap-3">
          <span>
            You are working inside <strong>{actingAs.name}</strong>
            {actingAs.code && <span className="font-data text-xs"> ({actingAs.code})</span>} as Platform Administrator. Changes you make are recorded under your name.
          </span>
          <button onClick={backToPlatform} className="font-semibold underline underline-offset-2 hover:text-chalkboard-dark">
            {hasPlatformSession() ? "Back to all schools" : "Sign in again"}
          </button>
        </div>
      )}
      <header className="bg-chalkboard text-manila px-8 py-4 flex items-start justify-between gap-6">
        <div className="flex items-start gap-8 min-w-0">
          <div className="font-data text-xs tracking-[0.2em] uppercase text-marigold-light shrink-0 pt-1">
            {isPlatform ? "Platform Administration" : "School Management System"}
          </div>
          <nav className="flex flex-wrap gap-x-5 gap-y-2">
            {items.filter((item) => (!item.module || features.data?.[item.module] === true) && (!item.roles || isPlatform || canSee(role, item.roles))).map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) =>
                  `text-sm pb-1 border-b-2 transition-colors ${
                    isActive
                      ? "border-marigold text-manila"
                      : "border-transparent text-manila/70 hover:text-manila"
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </div>
        <button onClick={logout} className="shrink-0 text-sm text-manila/80 hover:text-manila underline underline-offset-2">
          Sign out
        </button>
      </header>

      <main className={`${wide ? "max-w-7xl" : "max-w-5xl"} mx-auto px-8 py-12`}>{children}</main>
    </div>
  );
}
