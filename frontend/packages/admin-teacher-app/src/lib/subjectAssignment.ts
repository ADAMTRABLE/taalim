/** Logic behind Setup > Subjects per class, kept free of React so it can be tested on its own. */

export type Mode = "subject_all_classes" | "all_subjects_class" | "all_all" | "custom";
export type Action = "assign" | "remove";

export const MODES: { value: Mode; label: string; hint: string }[] = [
  { value: "subject_all_classes", label: "One subject to all classes", hint: "Pick a subject; every class gets it." },
  { value: "all_subjects_class", label: "All subjects to one class", hint: "Pick a class; it gets every subject." },
  { value: "all_all", label: "All subjects to all classes", hint: "Every class takes every subject. Check the summary before confirming." },
  { value: "custom", label: "Choose subjects and classes", hint: "Tick several of each; every combination is made." },
];

export interface Choice { subjects: string[]; classes: string[] }
export interface BulkBody {
  academic_year: string;
  subjects?: string[]; class_levels?: string[];
  all_subjects?: boolean; all_class_levels?: boolean;
  dry_run?: boolean;
}

/** The request for a mode. "All" is sent as a flag, not a list, so a class or subject added later is included too. */
export function bulkBody(mode: Mode, choice: Choice, year: string, dryRun: boolean): BulkBody {
  const base: BulkBody = { academic_year: year, dry_run: dryRun };
  if (mode === "all_all") return { ...base, all_subjects: true, all_class_levels: true };
  if (mode === "subject_all_classes") return { ...base, subjects: choice.subjects.slice(0, 1), all_class_levels: true };
  if (mode === "all_subjects_class") return { ...base, class_levels: choice.classes.slice(0, 1), all_subjects: true };
  return { ...base, subjects: choice.subjects, class_levels: choice.classes };
}

/** Is the choice complete enough to preview? Returns the reason it is not. */
export function missingChoice(mode: Mode, choice: Choice): string | null {
  if (mode === "all_all") return null;
  if ((mode === "subject_all_classes" || mode === "custom") && choice.subjects.length === 0) return "Choose a subject.";
  if ((mode === "all_subjects_class" || mode === "custom") && choice.classes.length === 0) return "Choose a class.";
  return null;
}

export type Status = "none" | "configured" | "all";
export const STATUS_LABEL: Record<Status, string> = { none: "Not set up", configured: "Configured", all: "All subjects" };

export interface Preview { created?: number; already_assigned?: number; removed?: number; not_assigned?: number; assessments_kept?: number; classes?: string[]; subject_names?: string[] }

/** One plain sentence for the confirmation step. */
export function describePreview(action: Action, p: Preview): string {
  if (action === "assign") {
    const made = p.created ?? 0, had = p.already_assigned ?? 0;
    if (made === 0) return had ? `Nothing to add: all ${had} are already assigned.` : "Nothing to add.";
    return `Will add ${made} assignment${made === 1 ? "" : "s"}${had ? `; ${had} already exist and stay as they are` : ""}.`;
  }
  const gone = p.removed ?? 0;
  if (gone === 0) return "Nothing to remove: none of these are assigned.";
  const kept = p.assessments_kept ?? 0;
  return `Will remove ${gone} assignment${gone === 1 ? "" : "s"}${kept ? `. ${kept} assessment${kept === 1 ? "" : "s"} already made for them stay, with their marks` : ""}.`;
}

/** The (class, subject) pairs for a ticked matrix row or column, for the toggles. */
export const pairKey = (classId: string, subjectId: string) => `${classId}|${subjectId}`;
export const assignedSet = (pairs: [string, string][]): Set<string> => new Set(pairs.map(([c, s]) => pairKey(c, s)));

/** What is missing to make a row/column fully ticked: the ids to assign. */
export function missingIn(ids: string[], isOn: (id: string) => boolean): string[] {
  return ids.filter((id) => !isOn(id));
}
