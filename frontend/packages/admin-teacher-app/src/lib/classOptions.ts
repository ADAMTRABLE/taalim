import { useClassLevels, useStreams } from "./queries/academics";

export interface ClassOption {
  /** "stream:<id>" or "level:<id>" — one string so a single <select> can hold both kinds. */
  value: string;
  label: string;
  stream?: string;
  classLevel?: string;
}

/**
 * Classes a teacher can pick: every stream, always shown with its class ("P5 - Blue"), plus any class
 * level with no streams (assessed/enrolled directly at class level).
 */
export function useClassOptions() {
  const levels = useClassLevels();
  const streams = useStreams();
  const options: ClassOption[] = [];
  if (levels.data && streams.data) {
    const levelById = new Map(levels.data.map((l) => [l.id, l]));
    const streamedLevels = new Set(streams.data.map((s) => s.class_level));
    for (const s of streams.data) {
      options.push({ value: `stream:${s.id}`, label: s.label, stream: s.id, classLevel: s.class_level });
    }
    for (const l of levels.data) {
      if (!streamedLevels.has(l.id)) options.push({ value: `level:${l.id}`, label: l.name, classLevel: l.id });
    }
    void levelById;
  }
  return { options, isLoading: levels.isLoading || streams.isLoading };
}
