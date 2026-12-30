"use client";

import { Building2, Lock } from "lucide-react";
import Link from "next/link";
import { ConfirmButton } from "@/components/confirm-button";
import { FormError } from "@/components/form";
import { List, listRow } from "@/components/list";
import { useWorkspace } from "@/features/workspace/context";
import { messageOf } from "@/lib/api/client";
import { AccessDialog } from "./access-dialog";
import {
  useCollections,
  useDeleteCollection,
  usePrivateCollections,
  useSetAccess,
  type Collection,
} from "./api";
import { CollectionDialog } from "./collection-dialog";
import { workspacePath } from "@/lib/workspace-address";

function Visibility({ value }: { value: Collection["visibility"] }) {
  const Icon = value === "private" ? Lock : Building2;
  return (
    <span className="flex items-center gap-1.5 text-text-muted">
      <Icon size={16} strokeWidth={1.5} aria-hidden />
      {value === "private" ? "Private" : "Everyone"}
    </span>
  );
}

/** Private collections an admin isn't in. They see that these exist, never what is inside. */
function OtherPrivateCollections() {
  const { workspace, me } = useWorkspace();
  const collections = usePrivateCollections(workspace.slug, true);
  const setAccess = useSetAccess(workspace.slug);
  const items = collections.data?.pages
    .flatMap((page) => page.items)
    .filter((collection) => !collection.access);
  if (items?.length === 0 && !collections.hasNextPage) return null;
  return (
    <section aria-labelledby="other-private" className="space-y-3">
      <h2 id="other-private" className="text-base font-medium">
        Private collections you can&apos;t read
      </h2>
      <FormError>{setAccess.error && messageOf(setAccess.error)}</FormError>
      <List label="Private collections you can't read" query={collections}>
        {items?.map((collection) => (
          <li key={collection.id} className={listRow}>
            <span className="min-w-0 flex-1 basis-48">
              <span className="block truncate font-medium">{collection.name}</span>
              <span className="block truncate text-text-muted">
                Created by {collection.created_by_email}
              </span>
            </span>
            <AccessDialog slug={workspace.slug} id={collection.id} name={collection.name} />
            <ConfirmButton
              label="Give me access"
              accessibleLabel={`Give me access to ${collection.name}`}
              title={`Read ${collection.name}?`}
              onConfirm={() =>
                setAccess.mutate({ id: collection.id, userId: me.id, level: "read" })
              }
            >
              You will be able to read its documents. This is written to the audit log.
            </ConfirmButton>
          </li>
        ))}
      </List>
    </section>
  );
}

export function KnowledgePage() {
  const { workspace, isAdmin } = useWorkspace();
  const { slug, role } = workspace;
  const collections = useCollections(slug);
  const remove = useDeleteCollection(slug);
  const items = collections.data?.pages.flatMap((page) => page.items);
  const canCreate = role !== "viewer";
  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-xl font-medium">Knowledge Base</h1>
        {canCreate && <CollectionDialog slug={slug} />}
      </div>
      <FormError>{remove.error && messageOf(remove.error)}</FormError>
      {items?.length === 0 ? (
        <div className="rounded-xl border bg-surface p-8 text-center">
          <p className="font-medium">No collections yet</p>
          <p className="mt-1 text-text-muted">
            {canCreate
              ? "Collections group documents and decide who can see them. Create one to start uploading."
              : "Collections you can read will appear here."}
          </p>
        </div>
      ) : (
        <List label="Collections" query={collections}>
          {items?.map((collection) => (
            <li key={collection.id} className={listRow}>
              <span className="min-w-0 flex-1 basis-48">
                <Link
                  href={workspacePath(slug, `documents?collection=${collection.id}`)}
                  className="block truncate font-medium underline-offset-4 hover:underline"
                >
                  {collection.name}
                </Link>
                {collection.description && (
                  <span className="block truncate text-text-muted" title={collection.description}>
                    {collection.description}
                  </span>
                )}
              </span>
              <Visibility value={collection.visibility} />
              <span className="text-text-muted">
                {collection.document_count === 1
                  ? "1 document"
                  : `${collection.document_count} documents`}
              </span>
              {collection.visibility === "private" &&
                (isAdmin || collection.access === "manage") && (
                  <AccessDialog slug={slug} id={collection.id} name={collection.name} />
                )}
              {collection.access === "manage" && (
                <>
                  <CollectionDialog slug={slug} collection={collection} />
                  {collection.document_count === 0 && (
                    <ConfirmButton
                      danger
                      label="Delete"
                      accessibleLabel={`Delete ${collection.name}`}
                      title={`Delete ${collection.name}?`}
                      onConfirm={() => remove.mutate(collection.id)}
                    >
                      It is empty, so no documents are lost.
                    </ConfirmButton>
                  )}
                </>
              )}
            </li>
          ))}
        </List>
      )}
      {isAdmin && <OtherPrivateCollections />}
    </>
  );
}
