"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { api, type Schemas } from "@/lib/api/client";
import { RELOAD_MS, useList, useOrgChange } from "@/lib/api/queries";

export type Document = Schemas["DocumentOut"];
export type Version = Schemas["VersionOut"];
export type Status = Version["status"];
export type Stage = NonNullable<Document["latest_version"]["stage"]>;

const inProgress = (status: Status) => !["ready", "failed"].includes(status);

export const useDocuments = (
  slug: string,
  filters: { collection_id: string; status: string; q: string },
) =>
  useList<Document>(slug, "documents", {
    filters,
    reloadWhile: (document) => inProgress(document.latest_version.status),
  });

export const useDocument = (slug: string, id: string) =>
  useQuery({
    queryKey: ["org", slug, "documents", id],
    queryFn: () => api<Document>(`/orgs/${slug}/documents/${id}`),
    refetchInterval: ({ state }) =>
      state.data && inProgress(state.data.latest_version.status) ? RELOAD_MS : false,
    retry: false,
  });
/** `status` is part of the key, so the versions reload when the document's status changes. */
export const useVersions = (slug: string, id: string, status?: Status) =>
  useQuery({
    queryKey: ["org", slug, "documents", id, "versions", status],
    enabled: Boolean(status),
    queryFn: () => api<Version[]>(`/orgs/${slug}/documents/${id}/versions`),
    retry: false,
  });

export const useDownload = (slug: string, id: string) =>
  useMutation({
    mutationFn: (versionId: string) =>
      api<Schemas["DownloadUrl"]>(`/orgs/${slug}/documents/${id}/download-url?version_id=${versionId}`),
    // Storage answers with "attachment", so the page stays where it is.
    onSuccess: ({ url }) => window.location.assign(url),
  });

export const useRetry = (slug: string) =>
  useOrgChange(slug, (jobId: string) => api<Schemas["JobOut"]>(`/orgs/${slug}/jobs/${jobId}/retry`, "POST"));
