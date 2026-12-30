"use client";

import { ArrowUp, Square } from "lucide-react";
import { useCollections } from "@/features/collections/api";
import { Button } from "@/components/ui/button";

const MAX_CHARS = 2000;

export function Composer({
  slug,
  text,
  onText,
  collectionId,
  onCollection,
  busy,
  onSend,
  onStop,
}: {
  slug: string;
  text: string;
  onText: (text: string) => void;
  collectionId: string;
  onCollection: (id: string) => void;
  busy: boolean;
  onSend: () => void;
  onStop: () => void;
}) {
  const collections = useCollections(slug);
  const tooLong = text.trim().length > MAX_CHARS;
  const canSend = !busy && !tooLong && text.trim() !== "";
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (canSend) onSend();
      }}
      className="rounded-2xl border border-border-control bg-surface p-2 focus-within:ring-3 focus-within:ring-ring/50"
    >
      <label htmlFor="question" className="sr-only">
        Your question
      </label>
      <textarea
        id="question"
        rows={1}
        value={text}
        autoFocus
        placeholder="Ask about your documents"
        aria-describedby={tooLong ? "question-too-long" : undefined}
        aria-invalid={tooLong || undefined}
        onChange={(event) => onText(event.target.value)}
        onKeyDown={(event) => {
          // While an input method is composing a word, Enter only accepts that word.
          if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
          event.preventDefault();
          if (canSend) onSend();
        }}
        className="field-sizing-content max-h-48 w-full resize-none bg-transparent px-2 py-2 text-base outline-none placeholder:text-text-muted"
      />
      {tooLong && (
        <p id="question-too-long" role="alert" className="px-2 pb-2 text-xs text-danger">
          Shorten this to {MAX_CHARS.toLocaleString()} characters. It has{" "}
          {text.trim().length.toLocaleString()}.
        </p>
      )}
      <div className="flex items-center justify-between gap-2">
        <label className="flex min-w-0 items-center gap-2 text-text-muted">
          <span className="shrink-0 pl-2 text-xs">Search in</span>
          <select
            value={collectionId}
            onChange={(event) => onCollection(event.target.value)}
            className="h-11 max-w-48 min-w-0 truncate rounded-lg bg-surface px-1 text-text outline-none focus-visible:ring-3 focus-visible:ring-ring/50 md:h-9"
          >
            <option value="">All collections</option>
            {collections.data?.pages
              .flatMap((page) => page.items)
              .map((collection) => (
                <option key={collection.id} value={collection.id}>
                  {collection.name}
                </option>
              ))}
          </select>
        </label>
        {busy ? (
          <Button type="button" className="size-11 md:size-9" aria-label="Stop" onClick={onStop}>
            <Square aria-hidden fill="currentColor" />
          </Button>
        ) : (
          <Button type="submit" className="size-11 md:size-9" aria-label="Send" disabled={!canSend}>
            <ArrowUp aria-hidden />
          </Button>
        )}
      </div>
    </form>
  );
}
