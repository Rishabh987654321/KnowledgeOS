"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { LoadError, listRow } from "@/components/list";
import { buttonVariants } from "@/components/ui/button";
import { controlSize } from "@/components/form";
import { Skeleton } from "@/components/ui/skeleton";
import { useDocuments } from "@/features/documents/api";
import { failureReason } from "@/features/documents/failure";
import { StatusLabel } from "@/features/documents/status-label";
import { useWorkspace } from "@/features/workspace/context";
import { cn } from "@/lib/utils";
import { workspacePath } from "@/lib/workspace-address";
import { inProgress, useDashboard, useUsage } from "./api";
import { FirstSteps, useFirstSteps } from "./first-steps";
import { Meter } from "./meter";

const FAILURES_SHOWN = 5;

function Count({ value, href, children }: { value: number; href: string; children: ReactNode }) {
  return (
    <Link
      href={href}
      className="space-y-1 rounded-xl border bg-surface p-4 transition hover:-translate-y-0.5 hover:border-border-control hover:bg-surface-active"
    >
      <span className="block text-xl font-medium tabular-nums">{value.toLocaleString()}</span>
      {children}
    </Link>
  );
}

function Failures({ slug }: { slug: string }) {
  const failed = useDocuments(slug, { collection_id: "", status: "failed", q: "" });
  const items = failed.data?.pages[0].items;
  if (failed.isError) return <LoadError error={failed.error} retry={failed.refetch} />;
  if (!items?.length) return null;
  return (
    <section aria-labelledby="failures" className="space-y-3">
      <h2 id="failures" className="text-base font-medium">
        Needs attention
      </h2>
      <ul aria-label="Needs attention" className="divide-y rounded-xl border bg-surface">
        {items.slice(0, FAILURES_SHOWN).map((document) => (
          <li key={document.id} className={listRow}>
            <span className="min-w-0 flex-1 basis-64">
              <Link
                href={workspacePath(slug, `documents/${document.id}`)}
                className="block truncate font-medium underline-offset-4 hover:underline"
              >
                {document.title}
              </Link>
              <span className="block text-xs text-text-muted">
                {document.current_version_id &&
                  "The new version didn't work, so the old one is still used. "}
                {failureReason(document.latest_version.error_code)}
              </span>
            </span>
            <StatusLabel status="failed" />
          </li>
        ))}
      </ul>
      {items.length > FAILURES_SHOWN && (
        <Link
          href={workspacePath(slug, "documents?status=failed")}
          className="inline-block underline underline-offset-4"
        >
          Show all failed documents
        </Link>
      )}
    </section>
  );
}

function Limits({ slug }: { slug: string }) {
  const usage = useUsage(slug, true);
  if (usage.isError) return <LoadError error={usage.error} retry={usage.refetch} />;
  return (
    <section aria-labelledby="limits" className="space-y-3">
      <div className="flex items-baseline justify-between gap-4">
        <h2 id="limits" className="text-base font-medium">
          Limits
        </h2>
        <Link href={workspacePath(slug, "usage")} className="underline underline-offset-4">
          Usage by day
        </Link>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {usage.data ? (
          <>
            <Meter
              label="Questions today"
              {...usage.data.questions_today}
              note={`Up to ${usage.data.questions_per_person} per person. Resets at 00:00 UTC.`}
            />
            <Meter label="Documents" {...usage.data.documents} note="In all collections." />
          </>
        ) : (
          <>
            <Skeleton className="h-32 rounded-xl" />
            <Skeleton className="h-32 rounded-xl" />
          </>
        )}
      </div>
    </section>
  );
}

export function DashboardPage() {
  const { workspace, isAdmin } = useWorkspace();
  const { slug, role } = workspace;
  const dashboard = useDashboard(slug);
  const counts = dashboard.data?.documents;
  const waiting = counts ? inProgress(counts) : 0;
  const empty = counts && waiting + counts.ready + counts.failed === 0;
  const documents = workspacePath(slug, "documents");
  const { steps, hide } = useFirstSteps(dashboard.data?.first_steps);
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-xl font-medium">Dashboard</h1>
        {counts && counts.ready > 0 && (
          <Link href={workspacePath(slug, "chat")} className={cn(buttonVariants(), controlSize)}>
            Ask a question
          </Link>
        )}
      </div>
      {steps && dashboard.data && (
        <FirstSteps steps={steps} done={dashboard.data.first_steps} onHide={hide} />
      )}
      {dashboard.isError ? (
        <LoadError error={dashboard.error} retry={dashboard.refetch} />
      ) : !counts ? (
        <div role="status" aria-label="Loading dashboard" className="grid gap-4 sm:grid-cols-3">
          <Skeleton className="h-20 rounded-xl" />
          <Skeleton className="h-20 rounded-xl" />
          <Skeleton className="h-20 rounded-xl" />
        </div>
      ) : empty && steps ? null : empty ? (
        <div className="rounded-xl border bg-surface p-8 text-center">
          <p className="font-medium">No documents yet</p>
          <p className="mt-1 text-text-muted">
            {role === "viewer" ? (
              "Documents you can read will be counted here."
            ) : (
              <>
                <Link
                  href={workspacePath(slug, "knowledge")}
                  className="text-text underline underline-offset-4"
                >
                  Create a collection
                </Link>
                , add documents to it, and then ask about them.
              </>
            )}
          </p>
        </div>
      ) : (
        <>
          <section aria-label="Documents you can read" className="grid gap-4 sm:grid-cols-3">
            <Count value={counts.ready} href={`${documents}?status=ready`}>
              <StatusLabel status="ready" />
            </Count>
            <Count value={waiting} href={documents}>
              <StatusLabel status="processing" still={waiting === 0} />
            </Count>
            <Count value={counts.failed} href={`${documents}?status=failed`}>
              <StatusLabel status="failed" />
            </Count>
          </section>
          {counts.failed > 0 && <Failures slug={slug} />}
        </>
      )}
      {isAdmin && <Limits slug={slug} />}
    </>
  );
}
