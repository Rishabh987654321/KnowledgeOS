"use client";

import { useMutation } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Field, FormError, SubmitButton } from "@/components/form";
import { api, messageOf, type Workspace } from "@/lib/api/client";
import { useWorkspace } from "./context";

export function GeneralSettings() {
  const { workspace, isAdmin } = useWorkspace();
  const router = useRouter();
  const [name, setName] = useState(workspace.name);
  const save = useMutation({
    mutationFn: () => api<Workspace>(`/orgs/${workspace.slug}`, "PATCH", { name }),
    onSuccess: () => router.refresh(),
  });
  return (
    <>
      <h1 className="text-xl font-medium">Settings</h1>
      {isAdmin ? (
        <form
          className="max-w-sm space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate();
          }}
        >
          <Field
            id="name"
            label="Organization name"
            value={name}
            maxLength={80}
            required
            onChange={(event) => {
              setName(event.target.value);
              save.reset();
            }}
          />
          <FormError>{save.error && messageOf(save.error)}</FormError>
          <div className="flex items-center gap-3">
            <SubmitButton pending={save.isPending} disabled={!name.trim() || save.isPending}>
              Save name
            </SubmitButton>
            <span role="status" className="text-success">
              {save.isSuccess && "Saved"}
            </span>
          </div>
        </form>
      ) : (
        <p className="text-text-muted">Only owners and admins can change settings.</p>
      )}
    </>
  );
}
