import { useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { useCommunicationStatus } from "../lib/queries/communication";
import { MessagesTab } from "./messages/MessagesTab";
import { AnnouncementsTab } from "./messages/AnnouncementsTab";
import { HomeworkTab } from "./messages/HomeworkTab";

const TABS = [
  { key: "messages", label: "SMS to parents" },
  { key: "announcements", label: "Notices" },
  { key: "homework", label: "Homework" },
] as const;

export function MessagesPage() {
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("messages");
  const status = useCommunicationStatus();
  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Messages</h1>
      <p className="text-ink/60 text-sm mb-4">Text messages, notices and homework for parents.</p>
      {status.data && !status.data.sms_configured && (
        <p role="status" className="mb-6 rounded-sm border border-marigold/50 bg-marigold/10 px-4 py-3 text-sm text-ink">
          <b>Text messages are not being sent yet.</b> No SMS service is connected to this system, so every message is saved as
          “queued” and will not reach phones until one is. Notices and homework below are shown to parents in the Parent Portal and do not need SMS.
        </p>
      )}
      <div role="tablist" aria-label="Messages sections" className="flex gap-1 border-b border-ink/10 mb-6">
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
      {tab === "messages" && <MessagesTab smsConfigured={status.data?.sms_configured ?? false} />}
      {tab === "announcements" && <AnnouncementsTab />}
      {tab === "homework" && <HomeworkTab />}
    </AppShell>
  );
}
