"use client";

import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { FormError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useWorkspace } from "@/features/workspace/context";
import { messageOf, type Role } from "@/lib/api/client";
import {
  useChangeRole,
  useInvitations,
  useMembers,
  useRemoveMember,
  useRevoke,
  useTransferOwnership,
  type Member,
} from "./api";
import { ConfirmButton } from "./confirm-button";
import { InviteDialog } from "./invite-dialog";

const ROLE_NAMES: Record<Role, string> = {
  owner: "Owner",
  admin: "Admin",
  member: "Member",
  viewer: "Viewer",
};
const ASSIGNABLE: Role[] = ["admin", "member", "viewer"];
const row = "flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3";

type ListQuery = {
  isPending: boolean;
  isError: boolean;
  error: unknown;
  refetch: () => unknown;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => unknown;
};

function List({ label, query, children }: { label: string; query: ListQuery; children: ReactNode }) {
  if (query.isPending) {
    return (
      <div role="status" aria-label={`Loading ${label}`} className="space-y-2">
        <Skeleton className="h-14 rounded-xl" />
        <Skeleton className="h-14 rounded-xl" />
      </div>
    );
  }
  if (query.isError) {
    return (
      <div className="flex items-center justify-between gap-4 rounded-xl border bg-surface p-4">
        <p>{messageOf(query.error)}</p>
        <Button variant="outline" className="h-11 md:h-9" onClick={() => query.refetch()}>
          Try again
        </Button>
      </div>
    );
  }
  return (
    <div className="space-y-3">
      <ul aria-label={label} className="divide-y rounded-xl border bg-surface">
        {children}
      </ul>
      {query.hasNextPage && (
        <Button
          variant="outline"
          className="h-11 md:h-9"
          disabled={query.isFetchingNextPage}
          onClick={() => query.fetchNextPage()}
        >
          Show more
        </Button>
      )}
    </div>
  );
}

function Members() {
  const { workspace, me, isAdmin } = useWorkspace();
  const router = useRouter();
  const members = useMembers(workspace.slug);
  const changeRole = useChangeRole(workspace.slug);
  const remove = useRemoveMember(workspace.slug);
  const transfer = useTransferOwnership(workspace.slug);
  const error = changeRole.error ?? remove.error ?? transfer.error;

  function reset() {
    changeRole.reset();
    remove.reset();
    transfer.reset();
  }

  function memberRow(member: Member) {
    const isMe = member.user_id === me.id;
    const editable = isAdmin && !isMe && member.role !== "owner";
    return (
      <li key={member.user_id} className={row}>
        <span className="min-w-0 flex-1 basis-48 truncate" title={member.email}>
          {member.email}
          {isMe && <span className="text-text-muted"> (you)</span>}
        </span>
        {editable ? (
          <select
            aria-label={`Role for ${member.email}`}
            value={member.role}
            disabled={changeRole.isPending}
            className="h-11 rounded-lg border border-border-control bg-surface px-2 md:h-9"
            onChange={(event) => {
              reset();
              changeRole.mutate({ id: member.user_id, role: event.target.value as Role });
            }}
          >
            {ASSIGNABLE.map((role) => (
              <option key={role} value={role}>
                {ROLE_NAMES[role]}
              </option>
            ))}
          </select>
        ) : (
          <span className="text-text-muted">{ROLE_NAMES[member.role]}</span>
        )}
        {editable && workspace.role === "owner" && (
          <ConfirmButton
            label="Make owner"
            accessibleLabel={`Make ${member.email} the owner`}
            title={`Make ${member.email} the owner?`}
            onConfirm={() => {
              reset();
              transfer.mutate(member.user_id, { onSuccess: () => router.refresh() });
            }}
          >
            You will become an admin. Only the new owner can undo this.
          </ConfirmButton>
        )}
        {editable && (
          <ConfirmButton
            danger
            label="Remove"
            accessibleLabel={`Remove ${member.email}`}
            title={`Remove ${member.email}?`}
            onConfirm={() => {
              reset();
              remove.mutate(member.user_id);
            }}
          >
            They lose access to {workspace.name} straight away. You can invite them again later.
          </ConfirmButton>
        )}
      </li>
    );
  }

  return (
    <section aria-labelledby="members" className="space-y-3">
      <h2 id="members" className="text-base font-medium">
        Members
      </h2>
      <FormError>{error && messageOf(error)}</FormError>
      <List label="Members" query={members}>
        {members.data?.pages.flatMap((page) => page.items).map(memberRow)}
      </List>
    </section>
  );
}

function Invitations() {
  const { workspace } = useWorkspace();
  const invitations = useInvitations(workspace.slug, true);
  const revoke = useRevoke(workspace.slug);
  const items = invitations.data?.pages.flatMap((page) => page.items);
  return (
    <section aria-labelledby="invitations" className="space-y-3">
      <h2 id="invitations" className="text-base font-medium">
        Pending invitations
      </h2>
      <FormError>{revoke.error && messageOf(revoke.error)}</FormError>
      {items?.length === 0 ? (
        <p className="text-text-muted">Nobody is waiting to join.</p>
      ) : (
        <List label="Pending invitations" query={invitations}>
          {items?.map((invitation) => {
            const expires = new Date(invitation.expires_at);
            const expired = expires < new Date();
            return (
              <li key={invitation.id} className={row}>
                <span className="min-w-0 flex-1 basis-48 truncate">{invitation.email}</span>
                <span className="text-text-muted">{ROLE_NAMES[invitation.role]}</span>
                <span className={expired ? "text-danger" : "text-text-muted"}>
                  {expired ? "Expired" : `Expires ${expires.toLocaleDateString()}`}
                </span>
                <ConfirmButton
                  danger
                  label="Withdraw"
                  accessibleLabel={`Withdraw the invitation for ${invitation.email}`}
                  title={`Withdraw the invitation for ${invitation.email}?`}
                  onConfirm={() => revoke.mutate(invitation.id)}
                >
                  Their link stops working straight away.
                </ConfirmButton>
              </li>
            );
          })}
        </List>
      )}
    </section>
  );
}

export function TeamPage({ baseUrl }: { baseUrl: string }) {
  const { workspace, isAdmin } = useWorkspace();
  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-xl font-medium">Team</h1>
        {isAdmin && <InviteDialog slug={workspace.slug} baseUrl={baseUrl} />}
      </div>
      <Members />
      {isAdmin && <Invitations />}
    </>
  );
}
