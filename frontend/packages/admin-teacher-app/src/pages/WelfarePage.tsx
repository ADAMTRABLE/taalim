import { useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Notice, Tabs } from "../components/ui/Confidential";
import { DisciplineTab } from "./welfare/DisciplineTab";
import { MedicalTab } from "./welfare/MedicalTab";

const TABS = [
  { key: "discipline", label: "Discipline" },
  { key: "medical", label: "Medical" },
] as const;

export function WelfarePage() {
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("discipline");
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Pupil welfare</h1>
      <p className="text-ink/60 text-sm mb-4">Discipline incidents and medical information.</p>
      <Notice tone="warn">
        <b>Confidential.</b> You only see pupils you are responsible for, such as your own class. Head teachers and administrators see every pupil.
        Medical records can also be shared with a named person, such as the school nurse. Every change made here is recorded in the audit log.
      </Notice>
      <Tabs tabs={[...TABS]} value={tab} onChange={setTab} label="Welfare sections" />
      {tab === "discipline" ? <DisciplineTab /> : <MedicalTab />}
    </AppShell>
  );
}
