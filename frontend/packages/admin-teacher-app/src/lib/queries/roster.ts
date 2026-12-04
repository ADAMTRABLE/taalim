import { useQuery } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { fetchAllPages, unwrap } from "./util";

type Pupil = components["schemas"]["Pupil"];
type Enrollment = components["schemas"]["Enrollment"];

/** Active pupils in a stream (or class level, for unstreamed classes), name-sorted. */
export function useRoster(scope: { stream?: string; classLevel?: string }) {
  return useQuery({
    queryKey: ["roster", scope],
    enabled: Boolean(scope.stream || scope.classLevel),
    queryFn: async () => {
      const enrollments = await fetchAllPages<Enrollment>(
        (cursor) =>
          unwrap(
            api.GET("/api/v1/pupils/enrollments/", {
              params: {
                query: { stream: scope.stream, class_level: scope.stream ? undefined : scope.classLevel, status: "active", cursor },
              },
            }),
          ) as Promise<{ results: Enrollment[]; next?: string | null }>,
      );
      const pupils = await fetchAllPages<Pupil>(
        (cursor) =>
          unwrap(api.GET("/api/v1/pupils/", { params: { query: { cursor } } })) as Promise<{
            results: Pupil[];
            next?: string | null;
          }>,
      );
      const byId = new Map(pupils.map((p) => [p.id, p]));
      return enrollments
        .map((e) => byId.get(e.pupil))
        .filter((p): p is Pupil => Boolean(p))
        .sort((a, b) => `${a.last_name} ${a.first_name}`.localeCompare(`${b.last_name} ${b.first_name}`));
    },
  });
}

/** Every pupil in the school (all pages) — for pickers. Fine at primary-school scale; swap for server search if a school grows into the thousands. */
export function useAllPupils() {
  return useQuery({
    queryKey: ["pupils-all"],
    queryFn: () =>
      fetchAllPages<Pupil>(
        (cursor) =>
          unwrap(api.GET("/api/v1/pupils/", { params: { query: { cursor } } })) as Promise<{
            results: Pupil[];
            next?: string | null;
          }>,
      ),
  });
}
