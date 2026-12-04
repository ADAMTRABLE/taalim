import { useQuery } from "@tanstack/react-query";
import { api } from "../apiClient";
import { unwrap } from "./util";

export interface SetupCheck { key: string; group: string; title: string; level: "required" | "recommended"; done: boolean; detail: string; to: string; who: string }
export interface SetupStatus { checks: SetupCheck[]; required_open: number; recommended_open: number; total: number; done: number; ready: boolean }

/* eslint-disable @typescript-eslint/no-explicit-any */
export const useSetupStatus = (enabled = true) =>
  useQuery({
    queryKey: ["setup-status"], enabled, staleTime: 30_000, refetchOnMount: "always",
    queryFn: () => unwrap((api as any).GET("/api/v1/schools/me/setup-status/")) as Promise<SetupStatus>,
  });
