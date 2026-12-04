/**
 * UGX has no minor currency unit in practice, so the API's
 * `*_minor_units` integers ARE whole shillings (see backend fees/models.py).
 * Money stays an integer end to end; this module is the only place it is
 * formatted or parsed.
 */
export function formatUGX(amount: number | null | undefined): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) return "—";
  const sign = amount < 0 ? "-" : "";
  return `${sign}UGX ${Math.abs(Math.trunc(amount)).toLocaleString("en-US")}`;
}

/** Parses what a person types ("1,200,000", " 50000 ") into whole shillings; null if not a positive whole number. */
export function parseUGX(input: string): number | null {
  const cleaned = input.replace(/[,\s]/g, "");
  if (!/^\d+$/.test(cleaned)) return null;
  const n = Number(cleaned);
  return Number.isSafeInteger(n) && n > 0 ? n : null;
}
