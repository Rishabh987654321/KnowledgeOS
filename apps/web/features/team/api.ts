"use client";

import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, type Role, type Schemas } from "@/lib/api/client";

type Page<T> = { items: T[]; next_cursor?: string | null };
export type Member = Schemas["MemberOut"];
export type Invitation = Schemas["InvitationOut"];

function useList<T>(slug: string, resource: string, enabled = true) {
  return useInfiniteQuery({
    queryKey: ["org", slug, resource],
    queryFn: ({ pageParam }) =>
      api<Page<T>>(
        `/orgs/${slug}/${resource}?limit=50${pageParam ? `&cursor=${encodeURIComponent(pageParam)}` : ""}`,
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor ?? null,
    enabled,
    retry: false,
  });
}

export const useMembers = (slug: string) => useList<Member>(slug, "members");
export const useInvitations = (slug: string, enabled: boolean) =>
  useList<Invitation>(slug, "invitations", enabled);

/** A change to the team. Lists reload afterwards, whether it worked or not. */
function useTeamChange<Input, Output = void>(
  slug: string,
  change: (input: Input) => Promise<Output>,
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSettled: () => client.invalidateQueries({ queryKey: ["org", slug] }),
  });
}

export const useChangeRole = (slug: string) =>
  useTeamChange(slug, ({ id, role }: { id: string; role: Role }) =>
    api<void>(`/orgs/${slug}/members/${id}`, "PATCH", { role }),
  );
export const useRemoveMember = (slug: string) =>
  useTeamChange(slug, (id: string) => api<void>(`/orgs/${slug}/members/${id}`, "DELETE"));
export const useTransferOwnership = (slug: string) =>
  useTeamChange(slug, (id: string) =>
    api<void>(`/orgs/${slug}/ownership-transfer`, "POST", { user_id: id }),
  );
export const useInvite = (slug: string) =>
  useTeamChange(slug, (body: { email: string; role: Role }) =>
    api<Schemas["InvitationCreated"]>(`/orgs/${slug}/invitations`, "POST", body),
  );
export const useRevoke = (slug: string) =>
  useTeamChange(slug, (id: string) => api<void>(`/orgs/${slug}/invitations/${id}`, "DELETE"));
