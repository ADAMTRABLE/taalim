const tones: Record<string, string> = {
  good: "bg-chalkboard/10 text-chalkboard",
  warn: "bg-marigold/15 text-marigold-dark",
  bad: "bg-stamp/10 text-stamp",
  neutral: "bg-ink/5 text-ink/60",
};

const statusTone: Record<string, keyof typeof tones> = {
  paid: "good", confirmed: "good", published: "good",
  partially_paid: "warn", pending: "warn", open: "warn", draft: "neutral",
  void: "bad", failed: "bad", reversed: "bad",
};

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className={`inline-block px-2 py-0.5 rounded-sm text-xs font-semibold uppercase tracking-wide ${tones[statusTone[status] ?? "neutral"]}`}>
      {status.replace(/_/g, " ")}
    </span>
  );
}
