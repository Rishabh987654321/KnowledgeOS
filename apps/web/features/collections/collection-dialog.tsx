"use client";

import { useState } from "react";
import { controlSize, Field, FormError, Select, SubmitButton } from "@/components/form";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { messageOf } from "@/lib/api/client";
import { useSaveCollection, type Collection } from "./api";

/** Creates a collection, or edits the one it is given. */
export function CollectionDialog({ slug, collection }: { slug: string; collection?: Collection }) {
  const [open, setOpen] = useState(false);
  const save = useSaveCollection(slug);
  const title = collection ? `Edit ${collection.name}` : "New collection";
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        save.reset();
      }}
    >
      <DialogTrigger
        render={
          <Button
            className={controlSize}
            variant={collection ? "ghost" : "default"}
            aria-label={collection && title}
          />
        }
      >
        {collection ? "Edit" : "New collection"}
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>A collection decides who can see the documents in it.</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            save.mutate(
              {
                id: collection?.id,
                name: String(form.get("name")),
                description: String(form.get("description")),
                visibility: form.get("visibility") as Collection["visibility"],
              },
              { onSuccess: () => setOpen(false) },
            );
          }}
        >
          <Field
            id="name"
            label="Name"
            required
            maxLength={80}
            autoComplete="off"
            defaultValue={collection?.name}
          />
          <Field
            id="description"
            label="Description (optional)"
            maxLength={500}
            autoComplete="off"
            defaultValue={collection?.description ?? ""}
          />
          <Select id="visibility" label="Who can see it" defaultValue={collection?.visibility ?? "org"}>
            <option value="org">Everyone in the organization</option>
            <option value="private">Only people you add</option>
          </Select>
          <FormError>{save.error && messageOf(save.error)}</FormError>
          <SubmitButton pending={save.isPending}>
            {collection ? "Save changes" : "Create collection"}
          </SubmitButton>
        </form>
      </DialogContent>
    </Dialog>
  );
}
