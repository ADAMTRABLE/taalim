import { useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { StructuresTab } from "./fees/StructuresTab";
import { InvoicesTab } from "./fees/InvoicesTab";
import { PaymentsTab } from "./fees/PaymentsTab";
import { BursariesTab } from "./fees/BursariesTab";

const TABS = [
  { key: "structures", label: "Fee structures" },
  { key: "invoices", label: "Invoices" },
  { key: "payments", label: "Payments" },
  { key: "bursaries", label: "Bursaries & discounts" },
] as const;

export function FeesPage() {
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("structures");
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Fees</h1>
      <p className="text-ink/60 text-sm mb-6">Fee structures, invoices and payments. All amounts are in Uganda shillings.</p>
      <div role="tablist" aria-label="Fees sections" className="flex gap-1 border-b border-ink/10 mb-6">
        {TABS.map((t) => (
          <button
            key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)}
            className={`px-4 py-2 text-sm font-semibold -mb-px border-b-2 transition-colors ${
              tab === t.key ? "border-marigold text-ink" : "border-transparent text-ink/50 hover:text-ink"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === "structures" && <StructuresTab />}
      {tab === "invoices" && <InvoicesTab />}
      {tab === "payments" && <PaymentsTab />}
      {tab === "bursaries" && <BursariesTab />}
    </AppShell>
  );
}
