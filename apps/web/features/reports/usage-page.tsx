"use client";

import { LoadError } from "@/components/list";
import { Skeleton } from "@/components/ui/skeleton";
import { formatSize } from "@/features/documents/format";
import { useWorkspace } from "@/features/workspace/context";
import { useUsage } from "./api";
import { DailyBars } from "./daily-bars";

function Meter({ label, used, limit, note }: { label: string; used: number; limit: number; note: string }) {
  const full = used >= limit;
  return (
    <div className="space-y-2 rounded-xl border bg-surface p-4">
      <p className="text-text-muted">{label}</p>
      <p className="text-xl font-medium tabular-nums">
        {used} <span className="text-sm font-normal text-text-muted">of {limit}</span>
      </p>
      <meter aria-label={label} min={0} max={limit} value={used} className="sr-only" />
      <div aria-hidden className="h-1.5 rounded-full bg-surface-active">
        <div
          className={full ? "h-full rounded-full bg-danger" : "h-full rounded-full bg-text"}
          style={{ width: `${Math.min((used / limit) * 100, 100)}%` }}
        />
      </div>
      <p className={full ? "text-xs text-danger" : "text-xs text-text-muted"}>
        {full ? "The limit is reached. " : ""}
        {note}
      </p>
    </div>
  );
}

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
