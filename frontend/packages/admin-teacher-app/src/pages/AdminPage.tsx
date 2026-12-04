import { useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { PeopleTab } from "./admin/PeopleTab";
import { RolesTab } from "./admin/RolesTab";
import { AuditTab } from "./admin/AuditTab";
import { SettingsTab } from "./admin/SettingsTab";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";

export function AdminPage() {
  const tokens = useAuthStore((s) => s.tokens);
  const role = tokens ? decodeJwtClaims(tokens.access)?.role : undefined;
  const isAdmin = role === "school_admin" || role === "platform_super_admin";
  const tabs = [
    ...(isAdmin ? [{ key: "people", label: "People & access" }, { key: "roles", label: "Roles" }] : []),
    { key: "audit", label: "Audit log" },
    ...(isAdmin ? [{ key: "settings", label: "School settings" }] : []),
  ];
  const [tab, setTab] = useState(tabs[0].key);
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Administration</h1>
      <p className="text-ink/60 text-sm mb-6">Who can sign in and what they can do, what has changed and who changed it, and the school's own settings.</p>
      <div role="tablist" aria-label="Administration sections" className="flex flex-wrap gap-1 border-b border-ink/10 mb-6">
        {tabs.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)}
            className={`px-4 py-2 text-sm font-semibold -mb-px border-b-2 transition-colors ${tab === t.key ? "border-marigold text-ink" : "border-transparent text-ink/50 hover:text-ink"}`}>{t.label}</button>
        ))}
      </div>
      {tab === "people" && <PeopleTab />}
      {tab === "roles" && <RolesTab />}
      {tab === "audit" && <AuditTab />}
      {tab === "settings" && <SettingsTab />}
    </AppShell>
  );
}
