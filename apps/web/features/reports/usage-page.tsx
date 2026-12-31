"use client";

import { ThumbsDown, ThumbsUp } from "lucide-react";
import { LoadError } from "@/components/list";
import { Skeleton } from "@/components/ui/skeleton";
import { formatSize } from "@/features/documents/format";
import { useWorkspace } from "@/features/workspace/context";
import { useUsage } from "./api";
import { DailyBars } from "./daily-bars";
import { Meter } from "./meter";

export function UsagePage() {
  const { workspace, isAdmin } = useWorkspace();
  const usage = useUsage(workspace.slug, isAdmin);
  return (
    <>
      <h1 className="text-xl font-medium">Usage</h1>
      {!isAdmin ? (
        <p className="text-text-muted">Only owners and admins can see usage.</p>
      ) : usage.isError ? (
        <LoadError error={usage.error} retry={usage.refetch} />
      ) : !usage.data ? (
        <div role="status" aria-label="Loading usage" className="grid gap-4 sm:grid-cols-2">
          <Skeleton className="h-32 rounded-xl" />
          <Skeleton className="h-32 rounded-xl" />
        </div>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <Meter
              label="Questions today"
              used={usage.data.questions_today.used}
              limit={usage.data.questions_today.limit}
              note={`Up to ${usage.data.questions_per_person} per person. Resets at 00:00 UTC.`}
            />
            <Meter
              label="Documents"
              used={usage.data.documents.used}
              limit={usage.data.documents.limit}
              note={`${formatSize(usage.data.stored_bytes)} stored, older versions included.`}
            />
          </div>
          <DailyBars
            title="Questions a day"
            unit="question"
            days={usage.data.days.map(({ day, questions }) => ({ day, value: questions }))}
          />
          <DailyBars
            title="Tokens a day"
            unit="token"
            days={usage.data.days.map((d) => ({ day: d.day, value: d.answer_tokens + d.search_tokens }))}
          />
          <section aria-labelledby="ratings" className="rounded-xl border bg-surface p-4">
            <h2 id="ratings" className="font-medium">
              Answers rated
            </h2>
            <p className="mt-2 flex flex-wrap gap-x-6 gap-y-1">
              <span className="flex items-center gap-2">
                <ThumbsUp aria-hidden size={16} strokeWidth={1.5} />
                {usage.data.answers_rated.helpful.toLocaleString()} helpful
              </span>
              <span className="flex items-center gap-2">
                <ThumbsDown aria-hidden size={16} strokeWidth={1.5} />
                {usage.data.answers_rated.not_helpful.toLocaleString()} not helpful
              </span>
            </p>
            <p className="mt-2 text-xs text-text-muted">
              In the last 30 days. Chats are private, so you see how many and not which.
            </p>
          </section>
          <details className="rounded-xl border bg-surface">
            <summary className="cursor-pointer px-4 py-3 font-medium">Show as a table</summary>
            <div className="overflow-x-auto border-t">
              <table className="w-full text-right tabular-nums">
                <caption className="sr-only">Usage by day</caption>
                <thead className="text-xs text-text-muted">
                  <tr>
                    <th scope="col" className="px-4 py-2 text-left font-medium">Day (UTC)</th>
                    <th scope="col" className="px-4 py-2 font-medium">Questions</th>
                    <th scope="col" className="px-4 py-2 font-medium">Answer tokens</th>
                    <th scope="col" className="px-4 py-2 font-medium">Search tokens</th>
                  </tr>
                </thead>
                <tbody className="divide-y border-t">
                  {[...usage.data.days].reverse().map((day) => (
                    <tr key={day.day}>
                      <th scope="row" className="px-4 py-2 text-left font-normal">{day.day}</th>
                      <td className="px-4 py-2">{day.questions.toLocaleString()}</td>
                      <td className="px-4 py-2">{day.answer_tokens.toLocaleString()}</td>
                      <td className="px-4 py-2">{day.search_tokens.toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </>
  );
}
