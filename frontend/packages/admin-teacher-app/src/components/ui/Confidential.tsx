import type { ReactNode } from "react";

export function Notice({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" }) {
  const cls = tone === "warn" ? "border-marigold/50 bg-marigold/10" : "border-ink/15 bg-white/60";
  return <p role="note" className={`mb-6 rounded-sm border px-4 py-3 text-sm text-ink ${cls}`}>{children}</p>;
}

export function Tabs<T extends string>({ tabs, value, onChange, label }: { tabs: { key: T; label: string }[]; value: T; onChange: (k: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="flex gap-1 border-b border-ink/10 mb-6">
      {tabs.map((t) => (
        <button
          key={t.key} role="tab" aria-selected={value === t.key} onClick={() => onChange(t.key)}
          className={`px-4 py-2 text-sm font-semibold -mb-px border-b-2 transition-colors ${value === t.key ? "border-marigold text-ink" : "border-transparent text-ink/50 hover:text-ink"}`}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function TextArea({ label, id, ...props }: { label: string; id: string } & React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <div>
      <label htmlFor={id} className="block text-xs font-semibold uppercase tracking-wide text-ink/60 mb-1.5">{label}</label>
      <textarea id={id} rows={3} {...props}
        className="w-full border border-ink/20 bg-white rounded-sm px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-marigold" />
    </div>
  );
}
