import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { fetchAllPages, unwrap } from "./util";

type Page<T> = { results: T[]; next?: string | null };
const all = <T,>(fetchPage: (cursor?: string) => Promise<unknown>) => fetchAllPages<T>(fetchPage as (c?: string) => Promise<Page<T>>);

export type FeatureToggles = components["schemas"]["FeatureToggles"];
export type ModuleKey = keyof FeatureToggles;
export type TransportRoute = components["schemas"]["TransportRoute"];
export type TransportAssignment = components["schemas"]["PupilTransportAssignment"];
export type LibraryBook = components["schemas"]["LibraryBook"];
export type LibraryLoan = components["schemas"]["LibraryLoan"];
export type InventoryItem = components["schemas"]["InventoryItem"];
export type InventoryTransaction = components["schemas"]["InventoryTransaction"];

// ---- which optional modules are switched on ----
export function useFeatures(enabled = true) {
  return useQuery({
    queryKey: ["features"],
    enabled,
    staleTime: 60_000,
    queryFn: () => unwrap(api.GET("/api/v1/schools/me/features/")) as Promise<FeatureToggles>,
  });
}

export function useSetFeature() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (change: Partial<FeatureToggles>) => unwrap(api.PATCH("/api/v1/schools/me/features/", { body: change as never })),
    onSuccess: (data) => qc.setQueryData(["features"], data),
  });
}

// ---- transport ----
export function useRoutes(enabled = true) {
  return useQuery({
    queryKey: ["transport", "routes"], enabled,
    queryFn: () => all<TransportRoute>((cursor) => unwrap(api.GET("/api/v1/transport/routes/", { params: { query: { cursor } } }))),
  });
}
export function useRouteAssignments(route: string | null) {
  return useQuery({
    queryKey: ["transport", "assignments", route], enabled: !!route,
    queryFn: () => all<TransportAssignment>((cursor) => unwrap(api.GET("/api/v1/transport/assignments/", { params: { query: { route: route!, cursor } as never } }))),
  });
}
export function useSaveRoute() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { name: string; vehicle_info: string }) => unwrap(api.POST("/api/v1/transport/routes/", { body: b })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["transport"] }),
  });
}
export function useDeleteRoute() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => { const { error } = await api.DELETE("/api/v1/transport/routes/{id}/", { params: { path: { id } } }); if (error) throw error; },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["transport"] }),
  });
}
export function useAssignPupil() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { pupil: string; route: string }) => unwrap(api.POST("/api/v1/transport/assignments/", { body: b })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["transport"] }),
  });
}
export function useUnassignPupil() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => { const { error } = await api.DELETE("/api/v1/transport/assignments/{id}/", { params: { path: { id } } }); if (error) throw error; },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["transport"] }),
  });
}

// ---- library ----
export function useBooks(search: string, enabled = true) {
  return useQuery({
    queryKey: ["library", "books", search], enabled,
    queryFn: () => all<LibraryBook>((cursor) => unwrap(api.GET("/api/v1/library/books/", { params: { query: { cursor, search: search || undefined } as never } }))),
  });
}
export function useLoans(status: "out" | "overdue" | "returned" | "all", enabled = true) {
  return useQuery({
    queryKey: ["library", "loans", status], enabled,
    queryFn: () => all<LibraryLoan>((cursor) => unwrap(api.GET("/api/v1/library/loans/", { params: { query: { cursor, status: status === "all" ? undefined : status } as never } }))),
  });
}
const refreshLibrary = (qc: ReturnType<typeof useQueryClient>) => qc.invalidateQueries({ queryKey: ["library"] });
export function useSaveBook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { id?: string; title: string; author: string; isbn: string; total_copies: number }) =>
      b.id
        ? unwrap(api.PATCH("/api/v1/library/books/{id}/", { params: { path: { id: b.id } }, body: b }))
        : unwrap(api.POST("/api/v1/library/books/", { body: b })),
    onSuccess: () => refreshLibrary(qc),
  });
}
export function useDeleteBook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => { const { error } = await api.DELETE("/api/v1/library/books/{id}/", { params: { path: { id } } }); if (error) throw error; },
    onSuccess: () => refreshLibrary(qc),
  });
}
export function useBorrowBook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { book: string; pupil: string; borrowed_date: string; due_date: string }) =>
      unwrap(api.POST("/api/v1/library/books/{id}/borrow/", { params: { path: { id: b.book } }, body: { pupil: b.pupil, borrowed_date: b.borrowed_date, due_date: b.due_date } })),
    onSuccess: () => refreshLibrary(qc),
  });
}
export function useReturnBook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { loan: string; returned_date: string }) =>
      unwrap(api.POST("/api/v1/library/loans/{id}/return/", { params: { path: { id: b.loan } }, body: { returned_date: b.returned_date } })),
    onSuccess: () => refreshLibrary(qc),
  });
}

// ---- inventory ----
export function useItems(search: string, enabled = true) {
  return useQuery({
    queryKey: ["inventory", "items", search], enabled,
    queryFn: () => all<InventoryItem>((cursor) => unwrap(api.GET("/api/v1/inventory/items/", { params: { query: { cursor, search: search || undefined } as never } }))),
  });
}
export function useMovements(item: string, enabled = true) {
  return useQuery({
    queryKey: ["inventory", "movements", item], enabled,
    queryFn: () => all<InventoryTransaction>((cursor) => unwrap(api.GET("/api/v1/inventory/transactions/", { params: { query: { cursor, item: item || undefined } as never } }))),
  });
}
const refreshInventory = (qc: ReturnType<typeof useQueryClient>) => qc.invalidateQueries({ queryKey: ["inventory"] });
export function useSaveItem() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { id?: string; name: string; unit: string }) =>
      b.id
        ? unwrap(api.PATCH("/api/v1/inventory/items/{id}/", { params: { path: { id: b.id } }, body: b }))
        : unwrap(api.POST("/api/v1/inventory/items/", { body: b })),
    onSuccess: () => refreshInventory(qc),
  });
}
export function useDeleteItem() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => { const { error } = await api.DELETE("/api/v1/inventory/items/{id}/", { params: { path: { id } } }); if (error) throw error; },
    onSuccess: () => refreshInventory(qc),
  });
}
export function useRecordMovement() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { item: string; transaction_type: "in" | "out"; quantity: number; date: string }) =>
      unwrap(api.POST("/api/v1/inventory/transactions/", { body: b })),
    onSuccess: () => refreshInventory(qc),
  });
}
