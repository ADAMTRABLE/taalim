import { useMemo, useState } from "react";
import { useAllPupils } from "../lib/queries/roster";

/** Type-to-filter pupil select (name or admission number). */
export function PupilPicker({ id, value, onChange }: { id: string; value: string; onChange: (pupilId: string) => void }) {
  const { data: pupils } = useAllPupils();
  const [query, setQuery] = useState("");
  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = (pupils ?? []).filter(
      (p) => !q || `${p.first_name} ${p.last_name} ${p.admission_number}`.toLowerCase().includes(q) || p.id === value,
    );
    return list.sort((a, b) => a.last_name.localeCompare(b.last_name));
  }, [pupils, query, value]);

  return (
    <div>
      <label htmlFor={id} className="block text-xs font-semibold uppercase tracking-wide text-ink/60 mb-1.5">Pupil</label>
      <input
        aria-label="Filter pupils" placeholder="Type a name or admission no…" value={query} onChange={(e) => setQuery(e.target.value)}
        className="w-full border border-ink/20 bg-white rounded-sm px-3 py-2 text-sm mb-1.5 placeholder:text-ink/30 focus-visible:outline focus-visible:outline-2 focus-visible:outline-marigold"
      />
      <select
        id={id} value={value} required onChange={(e) => onChange(e.target.value)}
        className="w-full border border-ink/20 bg-white rounded-sm px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-marigold"
      >
        <option value="">Choose…</option>
        {matches.map((p) => (
          <option key={p.id} value={p.id}>{p.first_name} {p.last_name} — {p.admission_number}</option>
        ))}
      </select>
    </div>
  );
}
