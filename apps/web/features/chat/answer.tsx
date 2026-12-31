"use client";

import type { ComponentProps, CSSProperties, ReactNode } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { citationPlugin, numberSources, pageText } from "./citations";
import type { Citation } from "./stream";

const PLUGINS = [remarkGfm, citationPlugin];
const plain = ({ children }: { children?: ReactNode }) => <>{children}</>;

/**
 * An answer as formatted text. The text comes from a model that read documents, so it can't bring
 * HTML, images or links with it.
 */
export function AnswerText({
  text,
  citations,
  onOpen,
}: {
  text: string;
  /** Left out while the answer is being written: numbers show, but can't be opened yet. */
  citations?: Citation[];
  onOpen?: (sourceId: string) => void;
}) {
  const numbers = numberSources(text);
  const cite = ({ title }: ComponentProps<"cite">) => {
    const source = citations?.find((citation) => citation.source_id === title);
    const number = numbers.get(title ?? "");
    const style =
      "mx-0.5 inline-flex min-w-5 items-center justify-center rounded-sm px-1 align-super text-xs font-medium not-italic";
    if (!source?.available || !onOpen) {
      return <span className={`${style} ${citations ? "text-text-muted" : "text-evidence"}`}>{number}</span>;
    }
    return (
      <button
        type="button"
        aria-label={`Source ${number}: ${source.document_title}`}
        onClick={() => onOpen(source.source_id)}
        className={`${style} bg-evidence/10 text-evidence outline-none hover:bg-evidence/20 focus-visible:ring-3 focus-visible:ring-ring/50`}
      >
        {number}
      </button>
    );
  };
  return (
    <div className="answer text-base leading-[1.6] break-words">
      <Markdown
        remarkPlugins={PLUGINS}
        skipHtml
        components={{
          cite,
          a: plain,
          img: () => null,
          table: ({ children }) => (
            <div className="overflow-x-auto" tabIndex={0} role="group" aria-label="Table">
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}

export function SourceCards({
  text,
  citations,
  onOpen,
}: {
  text: string;
  citations: Citation[];
  onOpen: (sourceId: string) => void;
}) {
  const numbers = numberSources(text);
  const ordered = citations.toSorted(
    (a, b) => (numbers.get(a.source_id) ?? 99) - (numbers.get(b.source_id) ?? 99),
  );
  return (
    <ul aria-label="Sources" className="grid gap-2 sm:grid-cols-2">
      {ordered.map((source, index) => {
        const number = numbers.get(source.source_id);
        const place = [source.heading, pageText(source.page_start, source.page_end)];
        return (
          <li key={source.source_id} className="rise" style={{ "--i": index } as CSSProperties}>
            {source.available ? (
              <button
                type="button"
                onClick={() => onOpen(source.source_id)}
                className="flex h-full min-h-11 w-full gap-3 rounded-xl border bg-surface p-3 text-left outline-none hover:bg-surface-active focus-visible:ring-3 focus-visible:ring-ring/50"
              >
                <span className="font-medium text-evidence">{number}</span>
                <span className="min-w-0">
                  <span className="block truncate">{source.document_title}</span>
                  <span className="block truncate text-xs text-text-muted">
                    {place.filter(Boolean).join(" · ")}
                  </span>
                </span>
              </button>
            ) : (
              <p className="flex gap-3 rounded-xl border p-3 text-text-muted">
                <span>{number}</span>{" "}
                {source.deleted
                  ? "This source was deleted"
                  : "This source is no longer available to you"}
              </p>
            )}
          </li>
        );
      })}
    </ul>
  );
}
