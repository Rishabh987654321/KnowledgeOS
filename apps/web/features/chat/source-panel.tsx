"use client";

import Link from "next/link";
import { useCallback } from "react";
import { controlSize, FormError } from "@/components/form";
import { LoadError } from "@/components/list";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { useDownload } from "@/features/documents/api";
import { ApiError, messageOf } from "@/lib/api/client";
import { useSource } from "./api";
import { pageText } from "./citations";
import { workspacePath } from "@/lib/workspace-address";

export type OpenSource = { messageId: string; sourceId: string };

export function SourcePanel({
  slug,
  conversationId,
  source,
  onClose,
}: {
  slug: string;
  conversationId: string | null;
  source: OpenSource | null;
  onClose: () => void;
}) {
  return (
    <Sheet open={source !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="gap-0 overflow-y-auto data-[side=right]:w-full data-[side=right]:sm:max-w-lg">
        {source && conversationId && (
          <Content slug={slug} conversationId={conversationId} {...source} />
        )}
      </SheetContent>
    </Sheet>
  );
}

function Content({ slug, conversationId, messageId, sourceId }: OpenSource & { slug: string; conversationId: string }) {
  const source = useSource(slug, conversationId, messageId, sourceId);
  const download = useDownload(slug, source.data?.document_id ?? "");
  const showPassage = useCallback((mark: HTMLElement | null) => mark?.scrollIntoView({ block: "center" }), []);

  if (source.isError) {
    const gone = source.error instanceof ApiError && source.error.status === 404;
    return (
      <div className="space-y-4 p-4 pt-12">
        <SheetTitle>Source</SheetTitle>
        {gone ? (
          <p>This source was deleted, or is no longer available to you.</p>
        ) : (
          <LoadError error={source.error} retry={source.refetch} />
        )}
      </div>
    );
  }
  if (!source.data) {
    return (
      <div role="status" aria-label="Loading source" className="space-y-3 p-4 pt-12">
        <SheetTitle className="sr-only">Source</SheetTitle>
        <Skeleton className="h-6 w-48" />
        <Skeleton className="h-40" />
      </div>
    );
  }
  const { document_id, version_id, document_title, heading, before, passage, after } = source.data;
  const place = [heading, pageText(source.data.page_start, source.data.page_end)];
  return (
    <>
      <SheetHeader className="border-b pr-12">
        <SheetTitle className="break-words">{document_title}</SheetTitle>
        <SheetDescription>{place.filter(Boolean).join(" · ") || "Cited passage"}</SheetDescription>
      </SheetHeader>
      <div className="flex flex-wrap items-center gap-3 border-b p-4">
        <Button
          variant="outline"
          className={controlSize}
          disabled={download.isPending}
          onClick={() => download.mutate(version_id)}
        >
          Download file
        </Button>
        <Link href={workspacePath(slug, `documents/${document_id}`)} className="underline underline-offset-4">
          Open document
        </Link>
        <FormError>{download.error && messageOf(download.error)}</FormError>
      </div>
      {!source.data.is_current && (
        <p className="border-b p-4 text-text-muted">
          This is from an older version. The document has been replaced since.
        </p>
      )}
      <p className="p-4 leading-[1.6] break-words whitespace-pre-wrap">
        {before}
        <mark ref={showPassage} className="rounded-sm bg-evidence/20 text-text">
          {passage}
        </mark>
        {after}
      </p>
    </>
  );
}
