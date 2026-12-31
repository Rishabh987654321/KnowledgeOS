"use client";

import { useState } from "react";
import { Skeleton } from "@/components/ui/skeleton";
import { AnswerText, SourceCards } from "@/features/chat/answer";
import type { Citation } from "@/features/chat/stream";
import { usePlayback } from "./use-playback";

type Source = Citation & { before: string; passage: string; after: string };

const source = (
  number: number,
  document_title: string,
  heading: string,
  page: number,
  text: Pick<Source, "before" | "passage" | "after">,
): Source => ({
  source_id: `S${number}`,
  document_title,
  heading,
  page_start: page,
  page_end: page,
  available: true,
  deleted: false,
  ...text,
});

const EXAMPLES = [
  {
    question: "How much leave do new employees get, and can they carry it over?",
    answer:
      "New employees get **20 working days** of annual leave a year [S1]. They can carry over up to **5 unused days**, which must be used by 31 March [S2].",
    sources: [
      source(1, "Employee handbook", "Annual leave", 12, {
        before: "Leave is counted in working days and follows the calendar year. ",
        passage: "Every new employee receives 20 working days of annual leave per year.",
        after:
          " In the first year, the days are counted from the start date. Public holidays are not taken from this amount.",
      }),
      source(2, "Leave policy 2026", "Unused days", 3, {
        before: "Please plan your leave early, so that your team can cover for you. ",
        passage:
          "Up to 5 unused days may be carried into the next year and must be taken by 31 March.",
        after: " Any days left after that date expire.",
      }),
    ],
  },
  {
    question: "Which laptop will I get?",
    answer: null,
    sources: [],
  },
];

const NO_ANSWER = "Your documents don't answer this.";
/** Bold text and source numbers stay whole, so no half-written marks show. */
const wordsOf = (text: string) => text.match(/\*\*[^*]+\*\*\S*\s*|\[S\d+\]\S*\s*|\S+\s*/g) ?? [];

/** The product's own answer view, with made-up documents. */
export function Example() {
  const [chosen, setChosen] = useState(0);
  const [open, setOpen] = useState("S1");
  const { question, answer, sources } = EXAMPLES[chosen];
  const text = answer ?? NO_ANSWER;
  const words = wordsOf(text);
  const { box, step, finished, restart } = usePlayback(words.length);
  const shown = sources.find((item) => item.source_id === open);

  const whole = answer ? (
    <div className="space-y-5">
      <AnswerText text={answer} citations={sources} onOpen={setOpen} />
      <SourceCards text={answer} citations={sources} onOpen={setOpen} />
    </div>
  ) : (
    <div className="space-y-1 text-base leading-[1.6]">
      <p>{NO_ANSWER}</p>
      <p className="text-text-muted">Try another collection, or upload a document about it.</p>
    </div>
  );
  return (
    <section ref={box} aria-label="Example" className="overflow-hidden rounded-xl border bg-surface">
      <div className="flex flex-wrap items-center gap-2 border-b p-3">
        <p className="px-1 text-text-muted">Try an example:</p>
        {EXAMPLES.map((example, index) => (
          <button
            key={example.question}
            type="button"
            aria-pressed={index === chosen}
            onClick={() => {
              setChosen(index);
              setOpen("S1");
              restart();
            }}
            className="min-h-11 rounded-lg border px-3 py-1.5 text-left text-text-muted transition-colors outline-none hover:bg-surface-active focus-visible:ring-3 focus-visible:ring-ring/50 aria-pressed:border-border-control aria-pressed:bg-surface-active aria-pressed:text-text md:min-h-9"
          >
            {example.question}
          </button>
        ))}
      </div>
      <div className="grid md:min-h-80 md:grid-cols-[3fr_2fr]">
        <div className="space-y-5 bg-background p-5 md:p-8">
          <div>
            <p className="text-xs text-text-muted">You</p>
            <p className="text-base">{question}</p>
          </div>
          <div className="grid *:col-start-1 *:row-start-1 *:min-w-0">
            {finished ? (
              whole
            ) : (
              <>
                {/* Keeps the space, so that nothing below moves while the answer is written. */}
                <div aria-hidden inert className="invisible">
                  {whole}
                </div>
                {step < 1 ? (
                  <p className="shimmer h-fit w-fit text-base">
                    {step < -1 ? "Searching documents" : "Writing answer"}
                  </p>
                ) : (
                  <AnswerText text={words.slice(0, step).join("")} />
                )}
              </>
            )}
          </div>
        </div>
        <div aria-live="polite" className="min-h-64 border-t p-5 md:border-t-0 md:border-l md:p-8">
          {!finished ? (
            <div aria-hidden className="space-y-3">
              <Skeleton className="h-5 w-40" />
              <Skeleton className="h-3 w-28" />
              <Skeleton className="mt-6 h-3" />
              <Skeleton className="h-3 w-11/12" />
              <Skeleton className="h-3 w-4/5" />
            </div>
          ) : shown ? (
            <div key={shown.source_id} className="rise">
              <h3 className="text-base font-medium">{shown.document_title}</h3>
              <p className="text-text-muted">
                {shown.heading} · Page {shown.page_start}
              </p>
              <p className="mt-5 leading-[1.7]">
                {shown.before}
                <mark className="passage">{shown.passage}</mark>
                {shown.after}
              </p>
            </div>
          ) : (
            <p className="rise text-text-muted">
              None of the documents mention laptops, so there is no source to show and nothing is
              made up.
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
