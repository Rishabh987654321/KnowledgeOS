"use client";

import { api, type Role, type Schemas } from "@/lib/api/client";
import { useList, useOrgChange } from "@/lib/api/queries";

export type Member = Schemas["MemberOut"];
export type Invitation = Schemas["InvitationOut"];

export const useMembers = (slug: string) => useList<Member>(slug, "members");
export const useInvitations = (slug: string, enabled: boolean) =>
  useList<Invitation>(slug, "invitations", { enabled });

export const useChangeRole = (slug: string) =>
  useOrgChange(slug, ({ id, role }: { id: string; role: Role }) =>
    api<void>(`/orgs/${slug}/members/${id}`, "PATCH", { role }),
  );
export const useRemoveMember = (slug: string) =>
  useOrgChange(slug, (id: string) => api<void>(`/orgs/${slug}/members/${id}`, "DELETE"));
export const useTransferOwnership = (slug: string) =>
  useOrgChange(slug, (id: string) =>
    api<void>(`/orgs/${slug}/ownership-transfer`, "POST", { user_id: id }),
  );
export const useInvite = (slug: string) =>
  useOrgChange(slug, (body: { email: string; role: Role }) =>
    api<Schemas["InvitationCreated"]>(`/orgs/${slug}/invitations`, "POST", body),
  );
export const useRevoke = (slug: string) =>
  useOrgChange(slug, (id: string) => api<void>(`/orgs/${slug}/invitations/${id}`, "DELETE"));
