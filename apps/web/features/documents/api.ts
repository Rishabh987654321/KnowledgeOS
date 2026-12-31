"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { api, type Schemas } from "@/lib/api/client";
import { RELOAD_MS, useList, useOrgChange } from "@/lib/api/queries";
import { notify } from "@/lib/notify";

export type Document = Schemas["DocumentOut"];
export type Version = Schemas["VersionOut"];
export type Status = Version["status"];
export type Stage = NonNullable<Document["latest_version"]["stage"]>;

const inProgress = (status: Status) => !["ready", "failed"].includes(status);

export const isBusy = (document: Document) =>
  inProgress(document.latest_version.status) || document.reindex?.failed === false;

export const useDocuments = (
  slug: string,
  filters: { collection_id: string; status: string; q: string },
  enabled = true,
) =>
  useList<Document>(slug, "documents", {
    filters,
    enabled,
    reloadWhile: (document) => inProgress(document.latest_version.status),
  });

export const useDocument = (slug: string, id: string) =>
  useQuery({
    queryKey: ["org", slug, "documents", id],
    queryFn: () => api<Document>(`/orgs/${slug}/documents/${id}`),
    refetchInterval: ({ state }) =>
      state.data && isBusy(state.data) ? RELOAD_MS : false,
    retry: false,
  });
/** What is shown of the document is part of the key, so the versions reload when it changes. */
export const useVersions = (slug: string, id: string, document?: Document) =>
  useQuery({
    queryKey: [
      ...["org", slug, "documents", id, "versions"],
      document?.latest_version.id,
      document?.latest_version.status,
      document?.current_version_id,
    ],
    placeholderData: (previous) => previous,
    enabled: Boolean(document),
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

export const useActivate = (slug: string, id: string) =>
  useOrgChange(slug, (versionId: string) =>
    api<Document>(`/orgs/${slug}/documents/${id}/active-version`, "PUT", { version_id: versionId }),
    "Version switched",
  );

export const useReindex = (slug: string, id: string) =>
  useOrgChange(slug, () => api<Schemas["JobOut"]>(`/orgs/${slug}/documents/${id}/reindex`, "POST"), "Reindexing started");

export const useDeleteDocument = (slug: string) =>
  useMutation({
    mutationFn: (id: string) => api<Schemas["JobOut"]>(`/orgs/${slug}/documents/${id}`, "DELETE"),
    onSuccess: () => notify("Document deleted"),
  });

export const useRetry = (slug: string) =>
  useOrgChange(slug, (jobId: string) => api<Schemas["JobOut"]>(`/orgs/${slug}/jobs/${jobId}/retry`, "POST"), "Trying again");
