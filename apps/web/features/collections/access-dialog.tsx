"use client";

import { controlSize, FormError, Select, SubmitButton } from "@/components/form";
import { listRow, LoadError } from "@/components/list";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useMembers } from "@/features/team/api";
import { messageOf } from "@/lib/api/client";
import { useCollectionMembers, useSetAccess, type Access } from "./api";

const LEVELS = (
  <>
    <option value="read">Can read</option>
    <option value="write">Can upload</option>
    <option value="manage">Can manage</option>
  </>
);

function AccessList({ slug, id }: { slug: string; id: string }) {
  const people = useCollectionMembers(slug, id);
  const members = useMembers(slug);
  const setAccess = useSetAccess(slug);
  if (people.isPending) return <Skeleton className="h-24 rounded-xl" />;
  if (people.isError) return <LoadError error={people.error} retry={people.refetch} />;

  const added = new Set(people.data.map((person) => person.user_id));
  const others = (members.data?.pages.flatMap((page) => page.items) ?? []).filter(
    (member) => !added.has(member.user_id),
  );
  return (
    <div className="space-y-4">
      {people.data.length === 0 ? (
        <p className="text-text-muted">Nobody has access.</p>
      ) : (
        <ul aria-label="People with access" className="max-h-64 divide-y overflow-y-auto rounded-xl border">
          {people.data.map((person) => (
            <li key={person.user_id} className={listRow}>
              <span className="min-w-0 flex-1 basis-24 truncate" title={person.email}>
                {person.email}
              </span>
              {person.role === "viewer" ? (
                // Viewers never write, so offering more would promise something false.
                <span className="text-text-muted">Can read</span>
              ) : (
                <select
                  aria-label={`Access for ${person.email}`}
                  value={person.access_level}
                  disabled={setAccess.isPending}
                  className="h-11 rounded-lg border border-border-control bg-surface px-2 md:h-9"
                  onChange={(event) =>
                    setAccess.mutate({ id, userId: person.user_id, level: event.target.value as Access })
                  }
                >
                  {LEVELS}
                </select>
              )}
              <Button
                variant="ghost"
                className={controlSize}
                disabled={setAccess.isPending}
                aria-label={`Remove access for ${person.email}`}
                onClick={() => setAccess.mutate({ id, userId: person.user_id, level: null })}
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      {others.length > 0 && (
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            setAccess.mutate({
              id,
              userId: String(form.get("person")),
              level: form.get("level") as Access,
            });
          }}
        >
          <div className="min-w-0 flex-1 basis-40">
            <Select id="person" label="Person">
              {others.map((member) => (
                <option key={member.user_id} value={member.user_id}>
                  {member.email}
                </option>
              ))}
            </Select>
          </div>
          <Select id="level" label="Access">
            {LEVELS}
          </Select>
          <SubmitButton pending={setAccess.isPending}>Add</SubmitButton>
        </form>
      )}
      {members.hasNextPage && (
        <Button variant="outline" className={controlSize} onClick={() => members.fetchNextPage()}>
          Load more people
        </Button>
      )}
      <FormError>{setAccess.error && messageOf(setAccess.error)}</FormError>
    </div>
  );
}

export function AccessDialog({ slug, id, name }: { slug: string; id: string; name: string }) {
  return (
    <Dialog>
      <DialogTrigger
        render={
          <Button variant="ghost" className={controlSize} aria-label={`Manage access to ${name}`} />
        }
      >
        Access
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Who can see {name}</DialogTitle>
          <DialogDescription>
            Changes apply straight away and are written to the audit log.
          </DialogDescription>
        </DialogHeader>
        <AccessList slug={slug} id={id} />
      </DialogContent>
    </Dialog>
  );
}
