"use client";

import { useState } from "react";
import { Select } from "@/components/form";
import { List, listRow } from "@/components/list";
import { useWorkspace } from "@/features/workspace/context";
import { useAuditLog } from "./api";
import { AREAS, describe } from "./wording";

export function AuditLog() {
  const { workspace, isAdmin } = useWorkspace();
  const [area, setArea] = useState("");
  const entries = useAuditLog(workspace.slug, area, isAdmin);
  if (!isAdmin) return null;
  const items = entries.data?.pages.flatMap((page) => page.items);
  return (
    <section aria-labelledby="audit" className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 id="audit" className="text-base font-medium">
            Audit log
          </h2>
          <p className="text-text-muted">Names of documents you can&apos;t open are left out.</p>
        </div>
        <div className="w-44">
          <Select id="area" label="Show" value={area} onChange={(event) => setArea(event.target.value)}>
            <option value="">Everything</option>
            {Object.entries(AREAS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </div>
      </div>
      {items?.length === 0 ? (
        <p className="rounded-xl border bg-surface p-8 text-center text-text-muted">
          Nothing has happened here yet.
        </p>
      ) : (
        <List label="Audit log" query={entries}>
          {items?.map((entry) => (
            <li key={entry.id} className={listRow}>
              <span className="min-w-0 flex-1 basis-64">
                <span className="block break-words">{describe(entry)}</span>
                <span className="block truncate text-xs text-text-muted">
                  {entry.actor_email ?? "Unknown"}
                </span>
              </span>
              <time dateTime={entry.created_at} className="text-text-muted">
                {new Date(entry.created_at).toLocaleString()}
              </time>
            </li>
          ))}
        </List>
      )}
    </section>
  );
}
