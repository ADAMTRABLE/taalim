import { useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { CashUpTab } from "./finance/CashUpTab";
import { ArrearsTab, CollectionsTab } from "./finance/ReportsTab";
import { RefundsTab } from "./finance/RefundsTab";
import { CarryForwardTab } from "./finance/CarryForwardTab";

const TABS = [
  { key: "cashup", label: "Daily cash-up" },
  { key: "collections", label: "Collections by class" },
  { key: "arrears", label: "Arrears" },
  { key: "refunds", label: "Refunds" },
  { key: "carry", label: "Brought forward" },
] as const;

export function FinancePage() {
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("cashup");
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Finance</h1>
      <p className="text-ink/60 text-sm mb-6">The bursar's desk: close the day, see who has paid and who owes, return overpayments, carry arrears into a new term.</p>
      <div role="tablist" aria-label="Finance sections" className="flex flex-wrap gap-1 border-b border-ink/10 mb-6">
        {TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)}
            className={`px-4 py-2 text-sm font-semibold -mb-px border-b-2 transition-colors ${tab === t.key ? "border-marigold text-ink" : "border-transparent text-ink/50 hover:text-ink"}`}>{t.label}</button>
        ))}
      </div>
      {tab === "cashup" && <CashUpTab />}
      {tab === "collections" && <CollectionsTab />}
      {tab === "arrears" && <ArrearsTab />}
      {tab === "refunds" && <RefundsTab />}
      {tab === "carry" && <CarryForwardTab />}
    </AppShell>
  );
}
