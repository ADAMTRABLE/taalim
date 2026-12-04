export function StatTile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="bg-white/70 border border-ink/10 rounded-sm shadow-sm px-5 py-4">
      <div className="text-xs font-semibold uppercase tracking-wide text-ink/50">{label}</div>
      <div className="font-display text-2xl text-ink mt-1 leading-tight whitespace-nowrap">{value}</div>
      {note && <div className="text-xs text-ink/50 mt-1">{note}</div>}
    </div>
  );
}
