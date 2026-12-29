"use client";

import { useState } from "react";
import { Field, FormError, Select, SubmitButton } from "@/components/form";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { messageOf, type Role } from "@/lib/api/client";
import { useInvite } from "./api";

const size = "h-11 md:h-9";

function InviteForm({ slug, baseUrl }: { slug: string; baseUrl: string }) {
  const invite = useInvite(slug);
  const [copied, setCopied] = useState(false);

  if (invite.data) {
    const link = `${baseUrl}/invite#${invite.data.token}`;
    return (
      <div className="space-y-4">
        <Field
          id="link"
          label={`Invitation link for ${invite.data.email}`}
          value={link}
          readOnly
          className="font-mono"
          hint="Send this link yourself. It works once, for that address only, for 7 days. You won't be able to see it again."
          onFocus={(event) => event.target.select()}
        />
        <Button
          className={size}
          onClick={async () => {
            await navigator.clipboard.writeText(link);
            setCopied(true);
          }}
        >
          {copied ? "Copied" : "Copy link"}
        </Button>
      </div>
    );
  }
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        invite.mutate({ email: String(form.get("email")), role: form.get("role") as Role });
      }}
    >
      <Field id="email" label="Email" type="email" required autoComplete="off" />
      <Select id="role" label="Role" defaultValue="member">
        <option value="admin">Admin: manages people and settings</option>
        <option value="member">Member: uploads and asks questions</option>
        <option value="viewer">Viewer: asks questions only</option>
      </Select>
      <FormError>{invite.error && messageOf(invite.error)}</FormError>
      <SubmitButton pending={invite.isPending}>Create invitation link</SubmitButton>
    </form>
  );
}

export function InviteDialog({ slug, baseUrl }: { slug: string; baseUrl: string }) {
  return (
    <Dialog>
      <DialogTrigger render={<Button className={size} />}>Invite someone</DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Invite someone</DialogTitle>
          <DialogDescription>They join with the email address you enter here.</DialogDescription>
        </DialogHeader>
        <InviteForm slug={slug} baseUrl={baseUrl} />
      </DialogContent>
    </Dialog>
  );
}
