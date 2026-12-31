"use client";

import { useState, type CSSProperties } from "react";
import { cn } from "@/lib/utils";

const dayName = (day: string) =>
  new Date(`${day}T00:00:00Z`).toLocaleDateString(undefined, { day: "numeric", month: "short", timeZone: "UTC" });

/** One value a day. The line above it shows the day under the pointer, or the total. The same
 * numbers are in the table on the page, which is what screen readers get. */
export function DailyBars({
  title,
  days,
  unit,
}: {
  title: string;
  days: { day: string; value: number }[];
  unit: string;
}) {
  const [active, setActive] = useState<number | null>(null);
  const highest = Math.max(...days.map(({ value }) => value));
  const total = days.reduce((sum, { value }) => sum + value, 0);
  const count = (value: number) => `${value.toLocaleString()} ${unit}${value === 1 ? "" : "s"}`;
  const shown = active === null ? undefined : days[active];
  return (
    <figure className="space-y-3 rounded-xl border bg-surface p-4">
      <figcaption className="flex items-baseline justify-between gap-4">
        <span className="font-medium">{title}</span>
        <span className="text-text-muted tabular-nums">
          {shown
            ? `${dayName(shown.day)}: ${count(shown.value)}`
            : `${count(total)} in ${days.length} days`}
        </span>
      </figcaption>
      <div aria-hidden onPointerLeave={() => setActive(null)}>
        <div className="flex h-28 border-b">
          {days.map(({ day, value }, index) => (
            <div
              key={day}
              onPointerEnter={() => setActive(index)}
              className="flex h-full min-w-0 flex-1 items-end px-px"
            >
              {value > 0 && (
                <div
                  className={cn("grow-y w-full rounded-t-sm transition-colors", active === index ? "bg-text" : "bg-text-muted")}
                  style={{ height: `${Math.max((value / highest) * 100, 2)}%`, "--i": index } as CSSProperties}
                />
              )}
            </div>
          ))}
        </div>
        <div className="mt-1 flex justify-between text-xs text-text-muted">
          <span>{dayName(days[0].day)}</span>
          <span>Today</span>
        </div>
      </div>
    </figure>
  );
}
