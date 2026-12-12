/** Plain-language wording for the importer's machine-readable row errors. */
const REASONS: Record<string, string> = {
  missing_required_field: "is required but empty",
  duplicate_within_file: "appears more than once in this file",
  duplicate_within_file_review_before_merging: "appears more than once in this file — check whether it is the same person",
  already_exists_in_system: "already exists in the system",
  unparseable_date: "is not a date we can read (use 2026-03-31 or 31/03/2026)",
  date_in_future: "is in the future",
  no_matching_class_level: "does not match any class level in Setup",
  stream_required: "is required: this class is split into streams",
  no_matching_stream: "is not a stream of this class for this academic year",
  stream_belongs_to_other_class: "belongs to a different class",
  no_streams_for_class: "is not needed: this class has no streams (leave it empty)",
  no_academic_year: "cannot be checked because there is no academic year yet",
  no_matching_pupil: "does not match any pupil's admission number",
  negative_amount: "cannot be negative",
  zero_amount: "is zero, so there is nothing to import",
  unparseable_amount: "is not a whole number of shillings",
  unrecognised_value: "is not an accepted value",
  phone_belongs_to_someone_else: "already belongs to a guardian with a different name — check the name, or link the guardian from the pupil's page",
  already_linked_to_this_guardian: "is already linked to this guardian",
};

// Where the generic wording would leave the person guessing what IS accepted.
const SPECIFIC: Record<string, string> = {
  "sex:unrecognised_value": "is not recognised (use M, F, male or female, or leave it empty)",
  "relationship_type:unrecognised_value": "is not recognised (use mother, father, guardian or other)",
};

const FIELDS: Record<string, string> = {
  admission_number: "Admission number", first_name: "First name", last_name: "Last name", date_of_birth: "Date of birth",
  admission_date: "Admission date", class_level: "Class", stream: "Stream", sex: "Sex", phone: "Phone", relationship_type: "Relationship",
  linked_pupil_admission_number: "Pupil admission number", pupil_admission_number: "Pupil admission number",
  opening_balance_minor_units: "Opening balance",
};

export const fieldLabel = (f: string) => FIELDS[f] ?? f.replace(/_/g, " ");
/** `detail` (when the server gives one) names the exact classes and streams, so it is shown in place of the generic wording. */
export const describeError = (e: { field: string; reason: string; detail?: string }) =>
  e.detail ? `${fieldLabel(e.field)}: ${e.detail}` : `${fieldLabel(e.field)} ${SPECIFIC[`${e.field}:${e.reason}`] ?? REASONS[e.reason] ?? e.reason.replace(/_/g, " ")}`;

export interface EntityInfo {
  key: "pupils" | "guardians" | "opening_balances";
  title: string;
  blurb: string;
  columns: string[];
  needs: "academic_year" | "term" | null;
  order: string;
}

export const ENTITIES: EntityInfo[] = [
  {
    key: "pupils", title: "Pupils",
    blurb: "Admit many pupils at once, each enrolled in a class and, where the class has streams, in the right stream for the year you choose.",
    columns: ["admission_number", "first_name", "last_name", "class_level", "stream", "other_names", "date_of_birth", "sex", "admission_date"],
    needs: "academic_year", order: "Do this first.",
  },
  {
    key: "guardians", title: "Guardians",
    blurb: "Add parents or guardians and link each to a pupil already in the system. A parent with several children gets one row per child (same name and phone) and becomes one guardian.",
    columns: ["first_name", "last_name", "linked_pupil_admission_number", "phone", "email", "national_id", "relationship_type"],
    needs: null, order: "Import pupils first — each guardian must match an existing pupil.",
  },
  {
    key: "opening_balances", title: "Opening balances",
    blurb: "Bring across fees owed from before this system, as one opening-balance line per pupil.",
    columns: ["pupil_admission_number", "opening_balance_minor_units"],
    needs: "term", order: "Import pupils first. Amounts are whole Uganda shillings. Do not import the same term twice.",
  },
];

/** Minimal check that a file is plausibly CSV text before we send it. */
export function sniffCsv(text: string): { rows: number; warning: string | null } {
  const lines = text.replace(/^﻿/, "").split(/\r?\n/).filter((l) => l.trim() !== "");
  const warning = text.includes("�")
    ? "Some characters in this file could not be read (it may not be saved as UTF-8). Names with special letters may look wrong — in Excel use Save As → “CSV UTF-8”."
    : null;
  return { rows: Math.max(0, lines.length - 1), warning };
}
