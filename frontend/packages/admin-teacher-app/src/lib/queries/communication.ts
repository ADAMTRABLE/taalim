import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../apiClient";
import type { components } from "@sms/shared";
import { fetchAllPages, unwrap } from "./util";

export type Message = components["schemas"]["Message"];
export type MessageDetail = components["schemas"]["MessageDetail"];
export type Announcement = components["schemas"]["Announcement"];
export type Homework = components["schemas"]["Homework"];

type Page<T> = { results: T[]; next?: string | null };
const cursorOf = (next?: string | null) => (next ? new URL(next).searchParams.get("cursor") ?? undefined : undefined);

/** False until an SMS vendor is connected — the UI must say messages are only queued. */
export function useCommunicationStatus() {
  return useQuery({
    queryKey: ["communication", "status"],
    queryFn: () => unwrap(api.GET("/api/v1/communication/status/")),
  });
}

export function useMessages() {
  return useInfiniteQuery({
    queryKey: ["communication", "messages"],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET("/api/v1/communication/messages/", { params: { query: { cursor: pageParam } } })) as Promise<Page<Message>>,
    getNextPageParam: (last) => cursorOf(last.next),
  });
}

export function useMessageDetail(id: string | null) {
  return useQuery({
    queryKey: ["communication", "message", id],
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/api/v1/communication/messages/{id}/", { params: { path: { id: id! } } })),
  });
}

export interface SendMessageInput {
  body: string;
  audience_type: "individual" | "class" | "school_wide";
  pupil?: string;
  stream?: string;
  class_level?: string;
}

export function useSendMessage() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: SendMessageInput) => unwrap(api.POST("/api/v1/communication/messages/send/", { body: body as never })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["communication", "messages"] }),
  });
}

export function useSendFeeReminder() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (term: string) => unwrap(api.POST("/api/v1/communication/messages/send-fee-reminder/", { body: { term } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["communication", "messages"] }),
  });
}

export function useAnnouncements() {
  return useQuery({
    queryKey: ["communication", "announcements"],
    queryFn: () =>
      fetchAllPages<Announcement>((cursor) =>
        unwrap(api.GET("/api/v1/communication/announcements/", { params: { query: { cursor } } })) as Promise<Page<Announcement>>,
      ),
  });
}

export function useCreateAnnouncement() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Omit<Announcement, "id">) => unwrap(api.POST("/api/v1/communication/announcements/", { body: body as never })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["communication", "announcements"] }),
  });
}

export function useDeleteAnnouncement() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.DELETE("/api/v1/communication/announcements/{id}/", { params: { path: { id } } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["communication", "announcements"] }),
  });
}

export function useHomework() {
  return useQuery({
    queryKey: ["communication", "homework"],
    queryFn: () =>
      fetchAllPages<Homework>((cursor) =>
        unwrap(api.GET("/api/v1/communication/homework/", { params: { query: { cursor } } })) as Promise<Page<Homework>>,
      ),
  });
}

export function useCreateHomework() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Omit<Homework, "id">) => unwrap(api.POST("/api/v1/communication/homework/", { body: body as never })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["communication", "homework"] }),
  });
}
