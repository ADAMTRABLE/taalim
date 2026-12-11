/** Logic behind the Results Report Designer, kept free of React so it can be tested on its own. */
import type { ReportLayout } from "./queries/resultsReports";

export interface Draft {
  name: string; kind: string; set_types: string[]; fields: Record<string, boolean>; order: string[]; is_active: boolean;
}

export const emptyDraft = (allBlocks: string[]): Draft => ({ name: "", kind: "custom", set_types: [], fields: { percentage: true, contribution: true, grade: true }, order: allBlocks, is_active: true });

export const fromLayout = (l: ReportLayout, allBlocks: string[]): Draft => ({
  name: l.name, kind: l.kind, set_types: l.set_types, fields: { ...l.fields_shown }, is_active: l.is_active,
  order: [...l.column_order, ...allBlocks.filter((b) => !l.column_order.includes(b))],
});

/** Move a column block one place earlier (-1) or later (+1). Other blocks keep their order. */
export function moveBlock(order: string[], block: string, by: -1 | 1): string[] {
  const i = order.indexOf(block), j = i + by;
  if (i < 0 || j < 0 || j >= order.length) return order;
  const next = [...order];
  [next[i], next[j]] = [next[j], next[i]];
  return next;
}

export const toggleIn = (list: string[], id: string): string[] => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

/** What the API takes. Only the ticked figures are sent; a block that is switched off is left out of the order. */
export function layoutPayload(d: Draft, hiddenBlocks: string[]): Partial<ReportLayout> {
  return {
    name: d.name.trim(), kind: d.kind, set_types: d.set_types, is_active: d.is_active,
    fields_shown: Object.fromEntries(Object.entries(d.fields).filter(([, on]) => on)),
    column_order: d.order.filter((b) => !hiddenBlocks.includes(b)),
  };
}

/** Why the draft cannot be saved yet, or null. */
export function draftProblem(d: Draft): string | null {
  if (!d.name.trim()) return "Give the layout a name.";
  if (!Object.values(d.fields).some(Boolean)) return "Choose at least one thing to show.";
  return null;
}
