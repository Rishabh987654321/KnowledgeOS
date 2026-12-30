"use client";

import { useQuery } from "@tanstack/react-query";
import { api, type Schemas } from "@/lib/api/client";
import { RELOAD_MS, useList } from "@/lib/api/queries";

export type Usage = Schemas["UsageOut"];
export type AuditEntry = Schemas["AuditLogOut"];

export const useDashboard = (slug: string) =>
  useQuery({
    queryKey: ["org", slug, "dashboard"],
    queryFn: () => api<Schemas["DashboardOut"]>(`/orgs/${slug}/dashboard`),
    refetchInterval: ({ state }) =>
      state.data && inProgress(state.data.documents) > 0 ? RELOAD_MS : false,
    retry: false,
  });

export const inProgress = (counts: Schemas["DashboardOut"]["documents"]) =>
  counts.pending_upload + counts.queued + counts.processing;

export const useUsage = (slug: string, enabled: boolean) =>
  useQuery({
    queryKey: ["org", slug, "usage"],
    enabled,
    queryFn: () => api<Usage>(`/orgs/${slug}/usage`),
    retry: false,
  });

export const useAuditLog = (slug: string, area: string, enabled: boolean) =>
  useList<AuditEntry>(slug, "audit-logs", { filters: { area }, enabled });
