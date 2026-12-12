import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { fetchAllPages, unwrap } from "./util";

type Assessment = components["schemas"]["Assessment"];
type AssessmentRequest = components["schemas"]["AssessmentRequest"];
type AssessmentScore = components["schemas"]["AssessmentScore"];
type TermResult = components["schemas"]["TermResult"];

export interface ClassScope {
  term: string;
  subject: string;
  stream?: string;
  classLevel?: string;
}

export function useAssessments(scope: Partial<ClassScope>) {
  const enabled = Boolean(scope.term && scope.subject && (scope.stream || scope.classLevel));
  return useQuery({
    queryKey: ["assessments", scope],
    enabled,
    queryFn: () =>
      fetchAllPages<Assessment>((cursor) =>
        unwrap(
          api.GET("/api/v1/assessments/", {
            params: {
              // `for_stream` returns the stream's own assessments and the papers made for its whole class.
              query: {
                term: scope.term,
                subject: scope.subject,
                class_level: scope.classLevel,
                cursor,
                ...(scope.stream ? { for_stream: scope.stream } : {}),
              } as never,
            },
          }),
        ) as Promise<{ results: Assessment[]; next?: string | null }>,
      ),
  });
}

export function useCreateAssessment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AssessmentRequest) => unwrap(api.POST("/api/v1/assessments/", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["assessments"] }),
  });
}

export function useAssessmentScores(assessmentId: string | undefined) {
  return useQuery({
    queryKey: ["assessment-scores", assessmentId],
    enabled: Boolean(assessmentId),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/assessments/{id}/scores/", { params: { path: { id: assessmentId! } } }),
      ) as Promise<AssessmentScore[]>,
  });
}

export function useEnterScore(assessmentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (vars: { pupil: string; score?: string | null; status?: "present" | "absent" | "excused"; reason?: string }) =>
      unwrap(
        api.POST("/api/v1/assessments/{id}/enter-score/", {
          params: { path: { id: assessmentId } },
          body: { ...vars, status: vars.status ?? "present" },
        }),
      ),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["assessment-scores", assessmentId] }); queryClient.invalidateQueries({ queryKey: ["assessment-history", assessmentId] }); },
  });
}

export function useTermResults(scope: { term?: string; subject?: string }) {
  return useQuery({
    queryKey: ["term-results", scope],
    enabled: Boolean(scope.term && scope.subject),
    queryFn: () =>
      fetchAllPages<TermResult>((cursor) =>
        unwrap(
          api.GET("/api/v1/assessments/results/", {
            params: { query: { term: scope.term, subject: scope.subject, cursor } },
          }),
        ) as Promise<{ results: TermResult[]; next?: string | null }>,
      ),
  });
}

export function useComputeResults() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (scope: ClassScope) =>
      unwrap(
        api.POST("/api/v1/assessments/results/compute/", {
          body: {
            term: scope.term,
            subject: scope.subject,
            stream: scope.stream ?? null,
            class_level: scope.classLevel ?? null,
          },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["term-results"] }),
  });
}
