"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ConfirmButton } from "@/components/confirm-button";
import { controlSize, FormError } from "@/components/form";
import { listRow, LoadError } from "@/components/list";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useWorkspace } from "@/features/workspace/context";
import { ApiError, messageOf } from "@/lib/api/client";
import {
  isBusy,
  useActivate,
  useDeleteDocument,
  useDocument,
  useDownload,
  useReindex,
  useRetry,
  useVersions,
} from "./api";
import { canTryAgain, failureReason } from "./failure";
import { formatSize } from "./format";
import { ReplaceButton } from "./replace-button";
import { StatusLabel } from "./status-label";
import { workspacePath } from "@/lib/workspace-address";

export function DocumentPage({ id }: { id: string }) {
  const { slug } = useWorkspace().workspace;
  const document = useDocument(slug, id);
  const versions = useVersions(slug, id, document.data);
  const download = useDownload(slug, id);
  const retry = useRetry(slug);
  const activate = useActivate(slug, id);
  const reindex = useReindex(slug, id);
  const remove = useDeleteDocument(slug);
  const client = useQueryClient();
  const router = useRouter();
  const [uploadError, setUploadError] = useState<string | null>(null);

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
  const { current_version_id: current, reindex: again, can_delete: canDelete } = document.data;
  // The file answers come from, which isn't always the last one that was uploaded.
  const used = versions.data?.find((version) => version.id === current) ?? latest;
  const canWrite = document.data.access !== "read";
  const busy = isBusy(document.data);
  const failed = [download, retry, activate, reindex, remove].find((action) => action.error)?.error;

  function clearErrors() {
    setUploadError(null);
    for (const action of [download, retry, activate, reindex, remove]) action.reset();
  }

  function deleteDocument() {
    clearErrors();
    remove.mutate(id, {
      onSuccess: () => {
        // Leave first: this page would only load again to find nothing.
        router.replace(workspacePath(slug, "documents"));
        client.removeQueries({ queryKey: ["org", slug, "documents", id] });
        void client.invalidateQueries({ queryKey: ["org", slug] });
      },
    });
  }

  const details: [string, React.ReactNode][] = [
    [
      "Status",
      <span key="status" role="status">
        <StatusLabel status={latest.status} stage={latest.stage} />
        {latest.status === "failed" && (
          <span className="mt-1 block text-text-muted">{failureReason(latest.error_code)}</span>
        )}
        {current && current !== latest.id && latest.status !== "ready" && (
          <span className="mt-1 block text-text-muted">
            This is the new version. Until it is ready, answers use the active one below.
          </span>
        )}
        {again && (
          <span className="mt-1 block text-text-muted">
            {again.failed
              ? "Reindexing didn't work. The document can still be used."
              : "Reindexing. The document can still be used meanwhile."}
          </span>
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
    ["File", used.original_filename],
    ["Size", formatSize(used.size_bytes)],
    ...(used.page_count ? ([["Pages", used.page_count]] as [string, number][]) : []),
    ["Added", new Date(created_at).toLocaleString()],
  ];
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="min-w-0 flex-1 text-xl font-medium break-words">{title}</h1>
        <div className="flex flex-wrap gap-2">
          {canWrite && latest.job_id && latest.status === "failed" && canTryAgain(latest.error_code) && (
            <Button
              variant="outline"
              className={controlSize}
              disabled={retry.isPending}
              onClick={() => {
                clearErrors();
                if (latest.job_id) retry.mutate(latest.job_id);
              }}
            >
              Try again
            </Button>
          )}
          {canWrite && (
            <ReplaceButton
              slug={slug}
              documentId={id}
              onError={(message) => {
                clearErrors();
                setUploadError(message);
              }}
            />
          )}
          {canWrite && current && (
            <Button
              variant="outline"
              className={controlSize}
              disabled={busy || reindex.isPending}
              onClick={() => {
                clearErrors();
                reindex.mutate();
              }}
            >
              Reindex
            </Button>
          )}
          {(current || latest.status !== "pending_upload") && (
            <Button
              className={controlSize}
              disabled={download.isPending}
              onClick={() => download.mutate(current ?? latest.id)}
            >
              Download
            </Button>
          )}
          {canDelete && (
            <ConfirmButton danger label="Delete" title={`Delete ${title}?`} onConfirm={deleteDocument}>
              All its versions are removed for everyone, and this can&apos;t be undone. Answers that
              used it stay, but their sources can no longer be opened.
            </ConfirmButton>
          )}
        </div>
      </div>
      <FormError>{uploadError ?? (failed && messageOf(failed))}</FormError>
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
                <span className="min-w-0 flex-1 basis-48">
                  <span className="block">
                    Version {version.version_number}
                    {version.is_current && <span className="text-text-muted"> (active)</span>}
                  </span>
                  <span className="block truncate text-xs text-text-muted" title={version.original_filename}>
                    {version.original_filename}
                  </span>
                </span>
                <StatusLabel status={version.status} />
                <span className="text-text-muted">
                  {new Date(version.created_at).toLocaleDateString()}
                </span>
                {version.status !== "pending_upload" && (
                  <Button
                    variant="ghost"
                    className={controlSize}
                    aria-label={`Download version ${version.version_number}`}
                    disabled={download.isPending}
                    onClick={() => download.mutate(version.id)}
                  >
                    Download
                  </Button>
                )}
                {canWrite && version.status === "ready" && !version.is_current && (
                  <ConfirmButton
                    label="Use this version"
                    accessibleLabel={`Use version ${version.version_number}`}
                    title={`Use version ${version.version_number}?`}
                    onConfirm={() => {
                      clearErrors();
                      activate.mutate(version.id);
                    }}
                  >
                    New answers will use it for everyone, straight away. You can switch back.
                  </ConfirmButton>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
