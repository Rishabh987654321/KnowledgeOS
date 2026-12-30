"use client";

import { useQuery } from "@tanstack/react-query";
import { api, type Schemas } from "@/lib/api/client";
import { useList } from "@/lib/api/queries";

export type Usage = Schemas["UsageOut"];
export type AuditEntry = Schemas["AuditLogOut"];

export const useUsage = (slug: string, enabled: boolean) =>
  useQuery({
    queryKey: ["org", slug, "usage"],
    enabled,
    queryFn: () => api<Usage>(`/orgs/${slug}/usage`),
    retry: false,
  });

export const useAuditLog = (slug: string, area: string, enabled: boolean) =>
  useList<AuditEntry>(slug, "audit-logs", { filters: { area }, enabled });
