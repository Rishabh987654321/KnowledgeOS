"use client";

import { useQuery } from "@tanstack/react-query";
import { api, type Schemas } from "@/lib/api/client";
import { useList, useOrgChange } from "@/lib/api/queries";

export type Collection = Schemas["CollectionListItem"];
export type PrivateCollection = Schemas["PrivateCollectionOut"];
export type Access = Schemas["Access"];
type Changes = Schemas["CollectionUpdate"];

export const useCollections = (slug: string) => useList<Collection>(slug, "collections");
export const usePrivateCollections = (slug: string, enabled: boolean) =>
  useList<PrivateCollection>(slug, "collections/private", { enabled });

export const useSaveCollection = (slug: string) =>
  useOrgChange(slug, ({ id, ...body }: Schemas["CollectionCreate"] & { id?: string }) =>
    id
      ? api<Schemas["CollectionOut"]>(`/orgs/${slug}/collections/${id}`, "PATCH", body as Changes)
      : api<Schemas["CollectionOut"]>(`/orgs/${slug}/collections`, "POST", body),
    ({ id }) => (id ? "Collection saved" : "Collection created"),
  );
export const useDeleteCollection = (slug: string) =>
  useOrgChange(slug, (id: string) => api<void>(`/orgs/${slug}/collections/${id}`, "DELETE"), "Collection deleted");

export const useCollectionMembers = (slug: string, id: string) =>
  useQuery({
    queryKey: ["org", slug, "collections", id, "members"],
    queryFn: () =>
      api<Schemas["CollectionMemberOut"][]>(`/orgs/${slug}/collections/${id}/members`),
    retry: false,
  });
/** `level: null` takes access away. */
export const useSetAccess = (slug: string) =>
  useOrgChange(
    slug,
    ({ id, userId, level }: { id: string; userId: string; level: Access | null }) => {
      const path = `/orgs/${slug}/collections/${id}/members/${userId}`;
      return level
        ? api<void>(path, "PUT", { access_level: level })
        : api<void>(path, "DELETE");
    },
    ({ level }) => (level ? "Access saved" : "Access removed"),
  );
