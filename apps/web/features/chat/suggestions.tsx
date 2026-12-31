"use client";

import { ArrowUpRight } from "lucide-react";
import type { CSSProperties } from "react";
import { useSuggestions } from "./api";

/** Fills the question box and doesn't send: the words come from a document's headings, and people
 * should read a question before it is asked in their name. */
export function Suggestions({
  slug,
  collectionId,
  onChoose,
}: {
  slug: string;
  collectionId: string;
  onChoose: (question: string) => void;
}) {
  const { data } = useSuggestions(slug, collectionId);
  if (!data?.length) return null;
  return (
    <ul aria-label="Suggested questions" className="grid gap-2 pt-6 text-left sm:grid-cols-2">
      {data.map(({ question }, index) => (
        <li key={question} className="rise" style={{ "--i": index } as CSSProperties}>
          <button
            type="button"
            onClick={() => onChoose(question)}
            className="group flex h-full min-h-11 w-full items-start justify-between gap-3 rounded-xl border bg-surface p-3 text-left transition outline-none hover:border-border-control hover:bg-surface-active focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <span className="min-w-0 break-words">{question}</span>
            <ArrowUpRight
              aria-hidden
              size={16}
              strokeWidth={1.5}
              className="mt-0.5 shrink-0 text-text-muted transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5"
            />
          </button>
        </li>
      ))}
    </ul>
  );
}
