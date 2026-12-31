"use client";

import Link from "next/link";
import { useActionState, useEffect } from "react";
import { controlSize, Field, FormError, SubmitButton } from "@/components/form";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import type { Schemas } from "@/lib/api/client";
import { notify } from "@/lib/notify";
import { workspacePath } from "@/lib/workspace-address";
import { changePassword, deleteAccount } from "./actions";

export function ChangePassword() {
  const [state, run, pending] = useActionState(changePassword, {});
  useEffect(() => {
    if (state.done) notify("Password changed");
  }, [state.done]);
  return (
    <form action={run} className="max-w-sm space-y-4">
      <Field
        id="current-password"
        label="Current password"
        type="password"
        autoComplete="current-password"
        required
      />
      <Field
        id="new-password"
        label="New password"
        type="password"
        autoComplete="new-password"
        hint="At least 10 characters. This logs you out everywhere else."
        minLength={10}
        required
      />
      <FormError>{state.error}</FormError>
      <SubmitButton pending={pending}>Change password</SubmitButton>
    </form>
  );
}

const names = (organizations: Schemas["WorkspaceOut"][]) => organizations.map(({ name }) => name).join(", ");

export function DeleteAccount({ plan }: { plan: Schemas["DeletionPlan"] }) {
  const [state, run, pending] = useActionState(deleteAccount, {});
  if (plan.transfer_first.length > 0) {
    return (
      <div className="space-y-2">
        <p>
          You are the only owner of an organization that other people use. Make someone else the owner
          first:
        </p>
        <ul className="list-disc space-y-1 pl-5">
          {plan.transfer_first.map(({ slug, name }) => (
            <li key={slug}>
              <Link href={workspacePath(slug, "team")} className="underline underline-offset-4">
                {name}
              </Link>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <Dialog>
      <DialogTrigger render={<Button variant="destructive" className={controlSize} />}>
        Delete account
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Delete your account?</DialogTitle>
          <DialogDescription>This can&apos;t be undone.</DialogDescription>
        </DialogHeader>
        <ul className="list-disc space-y-2 pl-5">
          <li>Your login, email address and all your chats are deleted.</li>
          {plan.deleted.length > 0 && (
            <li>
              <strong className="font-medium">{names(plan.deleted)}</strong>: deleted with all its
              documents, because nobody else is in it.
            </li>
          )}
          {plan.left.length > 0 && (
            <li>
              <strong className="font-medium">{names(plan.left)}</strong>: you leave. Documents you
              uploaded stay there.
            </li>
          )}
        </ul>
        <form action={run} className="space-y-4">
          <Field
            id="password"
            label="Your password"
            type="password"
            autoComplete="current-password"
            required
          />
          <FormError>{state.error}</FormError>
          <SubmitButton variant="destructive" pending={pending}>
            {pending ? "Deleting" : "Delete my account"}
          </SubmitButton>
        </form>
      </DialogContent>
    </Dialog>
  );
}
