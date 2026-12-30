"use client";

import Link from "next/link";
import { useDeferredValue, useState } from "react";
import { Field, Select } from "@/components/form";
import { ListStates } from "@/components/list";
import { useCollections } from "@/features/collections/api";
import { useWorkspace } from "@/features/workspace/context";
import { useDocuments } from "./api";
import { failureReason } from "./failure";
import { formatSize } from "./format";
import { StatusLabel } from "./status-label";
import { STATUSES } from "./statuses";
import { Uploader } from "./uploader";
import { workspacePath } from "@/lib/workspace-address";

export function DocumentsPage({
  initialCollection,
  initialStatus,
}: {
  initialCollection: string;
  initialStatus: string;
}) {
  const { slug, role } = useWorkspace().workspace;
  const [collection, setCollection] = useState(initialCollection);
  const [status, setStatus] = useState(initialStatus);
  const [search, setSearch] = useState("");
  const collections = useCollections(slug);
  const documents = useDocuments(slug, {
    collection_id: collection,
    status,
    q: useDeferredValue(search.trim()),
  });

  const all = collections.data?.pages.flatMap((page) => page.items) ?? [];
  const writable = all.filter((item) => item.access !== "read");
  const items = documents.data?.pages.flatMap((page) => page.items);
  const filtered = Boolean(collection || status || search);

  return (
    <>
      <h1 className="text-xl font-medium">Documents</h1>
      {writable.length > 0 && (
        <Uploader slug={slug} collections={writable} selected={collection} />
      )}
      <div className="grid gap-4 sm:grid-cols-3">
        <Field
          id="search"
          type="search"
          label="Search by name"
          maxLength={200}
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <Select
          id="collection"
          label="Collection"
          value={collection}
          onChange={(event) => setCollection(event.target.value)}
        >
          <option value="">All collections</option>
          {all.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </Select>
        <Select
          id="status"
          label="Status"
          value={status}
          onChange={(event) => setStatus(event.target.value)}
        >
          <option value="">Any status</option>
          {Object.entries(STATUSES).map(([value, { label }]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
      </div>
      {items?.length === 0 ? (
        <div className="rounded-xl border bg-surface p-8 text-center">
          <p className="font-medium">{filtered ? "No documents match" : "No documents yet"}</p>
          <p className="mt-1 text-text-muted">
            {filtered ? (
              "Try another name, collection or status."
            ) : writable.length > 0 ? (
              "Choose files above to add the first one."
            ) : role !== "viewer" && collections.isSuccess ? (
              <>
                Documents live in collections.{" "}
                <Link href={workspacePath(slug, "knowledge")} className="text-text underline underline-offset-4">
                  Create a collection
                </Link>{" "}
                first.
              </>
            ) : (
              "Documents you can read will appear here."
            )}
          </p>
        </div>
      ) : (
        <ListStates label="Documents" query={documents}>
          <div className="overflow-hidden rounded-xl border bg-surface">
            <table className="w-full table-fixed text-left">
              <caption className="sr-only">Documents</caption>
              <thead className="border-b text-xs text-text-muted">
                <tr>
                  <th scope="col" className="px-4 py-2 font-medium">Name</th>
                  <th scope="col" className="hidden w-44 px-4 py-2 font-medium md:table-cell">Collection</th>
                  <th scope="col" className="w-32 px-4 py-2 font-medium">Status</th>
                  <th scope="col" className="hidden w-24 px-4 py-2 font-medium md:table-cell">Size</th>
                  <th scope="col" className="hidden w-32 px-4 py-2 font-medium md:table-cell">Added</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {items?.map((document) => (
                  <tr key={document.id}>
                    <td className="px-4 py-3">
                      <Link
                        href={workspacePath(slug, `documents/${document.id}`)}
                        title={document.latest_version.original_filename}
                        className="block truncate font-medium underline-offset-4 hover:underline"
                      >
                        {document.title}
                      </Link>
                      {document.latest_version.status === "failed" && (
                        <span className="block text-xs text-text-muted">
                          {document.current_version_id && "The new version didn't work, so the old one is still used. "}
                          {failureReason(document.latest_version.error_code)}
                        </span>
                      )}
                    </td>
                    <td className="hidden truncate px-4 py-3 text-text-muted md:table-cell">
                      {document.collection_name}
                    </td>
                    <td className="px-4 py-3">
                      <StatusLabel status={document.latest_version.status} />
                    </td>
                    <td className="hidden px-4 py-3 text-text-muted md:table-cell">
                      {formatSize(document.latest_version.size_bytes)}
                    </td>
                    <td className="hidden px-4 py-3 text-text-muted md:table-cell">
                      {new Date(document.created_at).toLocaleDateString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ListStates>
      )}
    </>
  );
}
