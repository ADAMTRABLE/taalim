import { useState } from "react";

export interface BarDatum { label: string; value: number; detail?: string }

/**
 * Horizontal bars for ranking/comparison: one hue (single series), thin marks,
 * data-end rounded 4px, anchored to a shared baseline, every value labelled
 * (few rows, so direct labels beat a gridded axis). Hover/focus shows detail.
 */
export function HBarChart({ data, format = (n) => String(n), color = "var(--viz-single)", max }: {
  data: BarDatum[]; format?: (n: number) => string; color?: string; max?: number;
}) {
  const [active, setActive] = useState<number | null>(null);
  const top = max ?? Math.max(...data.map((d) => d.value), 1);
  return (
    <ul className="space-y-3 m-0 p-0 list-none" role="list">
      {data.map((d, i) => (
        <li
          key={d.label} tabIndex={0}
          onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)} onFocus={() => setActive(i)} onBlur={() => setActive(null)}
          className="relative grid grid-cols-[8rem_1fr_6.5rem] items-center gap-3 text-sm rounded-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-marigold"
          aria-label={`${d.label}: ${format(d.value)}${d.detail ? `, ${d.detail}` : ""}`}
        >
          <span className="truncate text-ink/80" title={d.label}>{d.label}</span>
          <span className="h-5 flex items-center">
            <span
              style={{ width: `${Math.max((d.value / top) * 100, d.value > 0 ? 1.5 : 0)}%`, background: color, opacity: active === null || active === i ? 1 : 0.45 }}
              className="h-2.5 rounded-r-[4px] transition-opacity"
            />
          </span>
          <span className="font-data text-xs text-ink text-right">{format(d.value)}</span>
          {active === i && d.detail && (
            <span role="tooltip" className="absolute left-32 -top-7 z-10 bg-ink text-manila text-xs px-2 py-1 rounded-sm shadow whitespace-nowrap">{d.label} · {d.detail}</span>
          )}
        </li>
      ))}
    </ul>
  );
}
