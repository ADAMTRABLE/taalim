import { api, messageFrom } from "./api";
import type { components } from "@sms/shared";

export type ChildSummary = components["schemas"]["ChildSummary"];
export type ChildDetail = components["schemas"]["ChildDetail"];

export async function fetchChildren(): Promise<ChildSummary[]> {
  const { data, error } = await api.GET("/api/v1/parent/children/");
  if (error || !data) throw new Error(messageFrom(error, "Could not load your children."));
  return data;
}

export async function fetchChild(id: string): Promise<ChildDetail> {
  const { data, error } = await api.GET("/api/v1/parent/children/{pupil_id}/", { params: { path: { pupil_id: id } } });
  if (error || !data) throw new Error(messageFrom(error, "Could not load this child."));
  return data;
}

export type Notice = components["schemas"]["Notice"];
export type HomeworkItem = components["schemas"]["HomeworkItem"];

export async function fetchNotices(): Promise<Notice[]> {
  const { data, error } = await api.GET("/api/v1/parent/notices/");
  if (error || !data) throw new Error(messageFrom(error, "Could not load notices."));
  return data;
}

export async function fetchHomework(id: string): Promise<HomeworkItem[]> {
  const { data, error } = await api.GET("/api/v1/parent/children/{pupil_id}/homework/", { params: { path: { pupil_id: id } } });
  if (error || !data) throw new Error(messageFrom(error, "Could not load homework."));
  return data;
}

export type ParentMe = components["schemas"]["ParentMe"];

export async function fetchMe(): Promise<ParentMe> {
  const { data, error } = await api.GET("/api/v1/parent/me/");
  if (error || !data) throw new Error(messageFrom(error, "Could not load your account."));
  return data;
}

export async function saveEmail(email: string): Promise<ParentMe> {
  const { data, error } = await api.PATCH("/api/v1/parent/me/", { body: { email } });
  if (error || !data) throw new Error(messageFrom(error, "Could not save your email."));
  return data;
}

export async function requestPhoneChange(new_phone: string): Promise<ParentMe> {
  const { data, error } = await api.POST("/api/v1/parent/me/phone-change/", { body: { new_phone } });
  if (error || !data) throw new Error(messageFrom(error, "Could not send your request."));
  return data;
}

export async function saveEmergency(id: string, body: Record<string, string>): Promise<ChildDetail> {
  const { data, error } = await api.PATCH("/api/v1/parent/children/{pupil_id}/emergency/", { params: { path: { pupil_id: id } }, body: body as never });
  if (error || !data) throw new Error(messageFrom(error, "Could not save the contacts."));
  return data;
}

export async function forgotPassword(school: string, phone: string): Promise<string> {
  const { data, error } = await api.POST("/api/v1/parent/forgot-password/", { body: { school: school.trim().toLowerCase(), phone: phone.trim() } });
  if (error) throw new Error(messageFrom(error, "Could not send your request."));
  return (data as { detail?: string } | undefined)?.detail ?? "The school has been told.";
}

export interface FeedbackItem { id: string; topic: string; message: string; reply: string; replied_by: string; created_at: string }
/* eslint-disable @typescript-eslint/no-explicit-any */
export async function fetchFeedback(id: string): Promise<FeedbackItem[]> {
  const { data, error } = await (api as any).GET("/api/v1/parent/children/{pupil_id}/feedback/", { params: { path: { pupil_id: id } } });
  if (error || !data) throw new Error(messageFrom(error, "Could not load your comments."));
  return data;
}
export async function sendFeedback(id: string, topic: string, message: string): Promise<void> {
  const { error } = await (api as any).POST("/api/v1/parent/children/{pupil_id}/feedback/", { params: { path: { pupil_id: id } }, body: { topic, message } });
  if (error) throw new Error(messageFrom(error, "Could not send your comment."));
}
