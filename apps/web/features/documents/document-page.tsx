"use client";

import Link from "next/link";
import { controlSize, FormError } from "@/components/form";
import { listRow, LoadError } from "@/components/list";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useCollections } from "@/features/collections/api";
import { useWorkspace } from "@/features/workspace/context";
import { ApiError, messageOf } from "@/lib/api/client";
import { useDocument, useDownload, useRetry, useVersions } from "./api";
import { canTryAgain, failureReason } from "./failure";
import { formatSize } from "./format";
import { StatusLabel } from "./status-label";
import { workspacePath } from "@/lib/workspace-address";

export function DocumentPage({ id }: { id: string }) {
  const { slug } = useWorkspace().workspace;
  const document = useDocument(slug, id);
  const versions = useVersions(slug, id, document.data?.latest_version.status);
  const download = useDownload(slug, id);
  const retry = useRetry(slug);
  const collections = useCollections(slug);

  if (document.isPending) {
    return (
      <div role="status" aria-label="Loading document" className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-32 rounded-xl" />
      </div>
    );
  }
  if (document.isError) {
    const missing = document.error instanceof ApiError && [404, 422].includes(document.error.status);
    return missing ? (
      <div className="space-y-2">
        <h1 className="text-xl font-medium">Document not found</h1>
        <p className="text-text-muted">It doesn&apos;t exist, or you don&apos;t have access to it.</p>
        <Link href={workspacePath(slug, "documents")} className="inline-block underline underline-offset-4">
          Back to documents
        </Link>
      </div>
    ) : (
      <LoadError error={document.error} retry={document.refetch} />
    );
  }

  const { title, collection_id, collection_name, created_at, latest_version: latest } = document.data;
  const canWrite = collections.data?.pages
    .flatMap((page) => page.items)
    .some((collection) => collection.id === collection_id && collection.access !== "read");
  const details: [string, React.ReactNode][] = [
    [
      "Status",
      <span key="status" role="status">
        <StatusLabel status={latest.status} stage={latest.stage} />
        {latest.status === "failed" && (
          <span className="mt-1 block text-text-muted">{failureReason(latest.error_code)}</span>
        )}
      </span>,
    ],
    [
      "Collection",
      <Link
        key="collection"
        href={workspacePath(slug, `documents?collection=${collection_id}`)}
        className="underline-offset-4 hover:underline"
      >
        {collection_name}
      </Link>,
    ],
    ["File", latest.original_filename],
    ["Size", formatSize(latest.size_bytes)],
    ...(latest.page_count ? ([["Pages", latest.page_count]] as [string, number][]) : []),
    ["Added", new Date(created_at).toLocaleString()],
  ];
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="min-w-0 flex-1 text-xl font-medium break-words">{title}</h1>
        {canWrite && latest.job_id && latest.status === "failed" && canTryAgain(latest.error_code) && (
          <Button
            variant="outline"
            className={controlSize}
            disabled={retry.isPending}
            onClick={() => latest.job_id && retry.mutate(latest.job_id)}
          >
            Try again
          </Button>
        )}
        {latest.status !== "pending_upload" && (
          <Button
            className={controlSize}
            disabled={download.isPending}
            onClick={() => download.mutate(latest.id)}
          >
            Download
          </Button>
        )}
      </div>
      <FormError>
        {(download.error && messageOf(download.error)) || (retry.error && messageOf(retry.error))}
      </FormError>
      <dl className="grid gap-x-6 gap-y-3 rounded-xl border bg-surface p-4 sm:grid-cols-[8rem_1fr]">
        {details.map(([name, value]) => (
          <div key={name} className="contents">
            <dt className="text-text-muted">{name}</dt>
            <dd className="min-w-0 break-words">{value}</dd>
          </div>
        ))}
      </dl>
      <section aria-labelledby="versions" className="space-y-3">
        <h2 id="versions" className="text-base font-medium">
          Versions
        </h2>
        {versions.isError ? (
          <LoadError error={versions.error} retry={versions.refetch} />
        ) : (
          <ul aria-label="Versions" className="divide-y rounded-xl border bg-surface">
            {versions.data?.map((version) => (
              <li key={version.id} className={listRow}>
                <span className="min-w-0 flex-1 basis-48 truncate">
                  Version {version.version_number}
                  {version.is_current && <span className="text-text-muted"> (active)</span>}
                </span>
                <StatusLabel status={version.status} />
                <span className="text-text-muted">
                  {new Date(version.created_at).toLocaleDateString()}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
