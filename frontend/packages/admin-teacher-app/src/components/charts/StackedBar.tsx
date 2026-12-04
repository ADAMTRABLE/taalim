import { useState } from "react";

export interface Segment { key: string; label: string; value: number; color: string }

/**
 * One 100% stacked bar (part-to-whole). Segments are separated by a 2px surface
 * gap, each is directly labelled with name + count below the bar (colour is never
 * the only identity cue), and hover/focus shows the share.
 */
export function StackedBar({ segments }: { segments: Segment[] }) {
  const [active, setActive] = useState<string | null>(null);
  const total = segments.reduce((s, x) => s + x.value, 0);
  const shown = segments.filter((s) => s.value > 0);
  return (
    <div>
      <div className="flex h-5 gap-[2px] rounded-sm overflow-hidden" role="img"
        aria-label={segments.map((s) => `${s.label} ${s.value}`).join(", ")}>
        {shown.map((s) => (
          <span key={s.key} tabIndex={0} style={{ flexGrow: s.value, background: s.color, opacity: active === null || active === s.key ? 1 : 0.4 }}
            onMouseEnter={() => setActive(s.key)} onMouseLeave={() => setActive(null)} onFocus={() => setActive(s.key)} onBlur={() => setActive(null)}
            className="transition-opacity focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink" title={`${s.label}: ${s.value} (${Math.round((s.value / total) * 100)}%)`} />
        ))}
      </div>
      <ul className="flex flex-wrap gap-x-6 gap-y-1.5 mt-3 m-0 p-0 list-none text-sm">
        {segments.map((s) => (
          <li key={s.key} className="flex items-center gap-2" style={{ opacity: s.value === 0 ? 0.5 : 1 }}>
            <span className="inline-block w-2.5 h-2.5 rounded-[2px]" style={{ background: s.color }} aria-hidden />
            <span className="text-ink/80">{s.label}</span>
            <span className="font-data text-xs text-ink">{s.value}{total ? ` · ${Math.round((s.value / total) * 100)}%` : ""}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
