"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { api, type Schemas } from "@/lib/api/client";
import { useList } from "@/lib/api/queries";

export type Document = Schemas["DocumentOut"];
export type Version = Schemas["VersionOut"];
export type Status = Version["status"];

export const useDocuments = (
  slug: string,
  filters: { collection_id: string; status: string; q: string },
) => useList<Document>(slug, "documents", { filters });

export const useDocument = (slug: string, id: string) =>
  useQuery({
    queryKey: ["org", slug, "documents", id],
    queryFn: () => api<Document>(`/orgs/${slug}/documents/${id}`),
    retry: false,
  });
export const useVersions = (slug: string, id: string) =>
  useQuery({
    queryKey: ["org", slug, "documents", id, "versions"],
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
