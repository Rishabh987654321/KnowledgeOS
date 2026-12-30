"use client";

import type { ReactNode } from "react";
import { controlSize } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { messageOf } from "@/lib/api/client";

export const listRow = "flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3";

export type ListQuery = {
  isPending: boolean;
  isError: boolean;
  error: unknown;
  refetch: () => unknown;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => unknown;
};

export function LoadError({ error, retry }: { error: unknown; retry: () => unknown }) {
  return (
    <div className="flex items-center justify-between gap-4 rounded-xl border bg-surface p-4">
      <p>{messageOf(error)}</p>
      <Button variant="outline" className={controlSize} onClick={() => retry()}>
        Try again
      </Button>
    </div>
  );
}

/** Loading, error and "show more" around any paged list. */
export function ListStates({
  label,
  query,
  children,
}: {
  label: string;
  query: ListQuery;
  children: ReactNode;
}) {
  if (query.isPending) {
    return (
      <div role="status" aria-label={`Loading ${label}`} className="space-y-2">
        <Skeleton className="h-14 rounded-xl" />
        <Skeleton className="h-14 rounded-xl" />
      </div>
    );
  }
  if (query.isError) return <LoadError error={query.error} retry={query.refetch} />;
  return (
    <div className="space-y-3">
      {children}
      {query.hasNextPage && (
        <Button
          variant="outline"
          className={controlSize}
          disabled={query.isFetchingNextPage}
          onClick={() => query.fetchNextPage()}
        >
          Show more
        </Button>
      )}
    </div>
  );
}

export function List({ label, query, children }: { label: string; query: ListQuery; children: ReactNode }) {
  return (
    <ListStates label={label} query={query}>
      <ul aria-label={label} className="divide-y rounded-xl border bg-surface">
        {children}
      </ul>
    </ListStates>
  );
}
