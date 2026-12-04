/**
 * CSV export. Cells starting with = + - @ (or tab/CR) are prefixed with an
 * apostrophe so a spreadsheet can't execute them as formulas — pupil and
 * school names are user-entered, so this is a real injection vector.
 * Negative numbers and phone-number-shaped text (digits and separators only) are exempt.
 */
export function csvCell(value: unknown): string {
  if (value === null || value === undefined) return "";
  let text = String(value);
  const isNumber = typeof value === "number" && Number.isFinite(value);
  // Phone numbers ("+256 700 000 001", "(0414) 123-456") start with + or ( but contain only
  // digits and separators, so they cannot be a formula; leave them intact or a re-uploaded
  // file would carry a stray apostrophe into the phone column.
  const looksLikePhone = /^\+?[\d\s()-]+$/.test(text) && /\d/.test(text);
  if (!isNumber && !looksLikePhone && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function toCsv(headers: string[], rows: unknown[][]): string {
  return [headers, ...rows].map((r) => r.map(csvCell).join(",")).join("\r\n");
}

export function downloadCsv(filename: string, csv: string) {
  // BOM so Excel reads UTF-8 names correctly.
  const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
