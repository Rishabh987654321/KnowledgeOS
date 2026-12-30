"use client";

import { useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { controlSize, Select } from "@/components/form";
import { Button } from "@/components/ui/button";
import type { Collection } from "@/features/collections/api";
import { messageOf } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import { canRetry, FileUpload } from "./upload";

const AT_ONCE = 3;

type Item = {
  id: string;
  upload: FileUpload;
  state: "waiting" | "uploading" | "done" | "failed";
  percent: number;
  error?: string;
  retry?: boolean;
};

export function Uploader({
  slug,
  collections,
  selected,
}: {
  slug: string;
  collections: Collection[];
  selected: string;
}) {
  const client = useQueryClient();
  const [items, setItems] = useState<Item[]>([]);
  const [target, setTarget] = useState("");
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const queue = useRef<Item[]>([]);
  const running = useRef(0);
  const known = (id: string) => collections.some((collection) => collection.id === id);
  const collectionId = [target, selected].find(known) ?? collections[0]?.id ?? "";
  const busy = items.some((item) => item.state === "waiting" || item.state === "uploading");

  useEffect(() => {
    if (!busy) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [busy]);

  function change(id: string, values: Partial<Item>) {
    setItems((all) => all.map((item) => (item.id === id ? { ...item, ...values } : item)));
  }

  async function work() {
    if (running.current >= AT_ONCE) return;
    running.current += 1;
    for (let item = queue.current.shift(); item; item = queue.current.shift()) {
      const { id, upload } = item;
      change(id, { state: "uploading", percent: 0, error: undefined });
      try {
        await upload.run((percent) => change(id, { percent }));
        change(id, { state: "done" });
      } catch (error) {
        change(id, { state: "failed", error: messageOf(error), retry: canRetry(error) });
      }
      void client.invalidateQueries({ queryKey: ["org", slug] });
    }
    running.current -= 1;
  }

  function enqueue(added: Item[]) {
    queue.current.push(...added);
    for (let i = 0; i < added.length; i += 1) void work();
  }

  function add(files: FileList | null) {
    const added = Array.from(files ?? []).map((file): Item => ({
      id: crypto.randomUUID(),
      upload: new FileUpload(slug, collectionId, file),
      state: "waiting",
      percent: 0,
    }));
    setItems((all) => [...all.filter((item) => item.state !== "done"), ...added]);
    enqueue(added);
  }

  return (
    <section aria-label="Upload documents" className="space-y-3">
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          add(event.dataTransfer.files);
        }}
        className={cn(
          "flex flex-wrap items-end gap-4 rounded-xl border border-dashed border-border-control p-4 transition-colors",
          dragging && "bg-surface-active",
        )}
      >
        <div className="min-w-0 flex-1 basis-48">
          <Select
            id="upload-collection"
            label="Upload to"
            value={collectionId}
            onChange={(event) => setTarget(event.target.value)}
          >
            {collections.map((collection) => (
              <option key={collection.id} value={collection.id}>
                {collection.name}
                {collection.visibility === "private" ? " (private)" : ""}
              </option>
            ))}
          </Select>
        </div>
        <Button className={controlSize} onClick={() => input.current?.click()}>
          Choose files
        </Button>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          aria-label="Files to upload"
          accept=".pdf,.docx,.xlsx,.txt,.md,.markdown"
          onChange={(event) => {
            add(event.target.files);
            event.target.value = ""; // so the same file can be chosen again
          }}
        />
        <p className="basis-full text-xs text-text-muted">
          Or drop files here. PDF, Word (.docx), Excel (.xlsx), TXT or Markdown, up to 10 MB each.
        </p>
      </div>
      {items.length > 0 && (
        <ul aria-label="Uploads" className="divide-y rounded-xl border bg-surface">
          {items.map((item) => (
            <li key={item.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
              <span className="min-w-0 flex-1 basis-48 truncate" title={item.upload.file.name}>
                {item.upload.file.name}
              </span>
              {item.state === "waiting" && <span className="text-text-muted">Waiting</span>}
              {item.state === "uploading" && (
                <span className="flex items-center gap-2 text-text-muted">
                  <progress
                    aria-label={`Uploading ${item.upload.file.name}`}
                    max={100}
                    value={item.percent}
                    className="h-1.5 w-24 accent-text"
                  />
                  {item.percent < 100 ? `${item.percent}%` : "Checking"}
                </span>
              )}
              {item.state === "done" && (
                <span className="flex items-center gap-1.5 text-success">
                  <CircleCheck size={16} strokeWidth={1.5} aria-hidden /> Uploaded
                </span>
              )}
              {item.state === "failed" && (
                <>
                  <span role="alert" className="flex items-center gap-1.5 text-danger">
                    <CircleAlert size={16} strokeWidth={1.5} aria-hidden className="shrink-0" />
                    {item.error}
                  </span>
                  {item.retry && (
                    <Button
                      variant="outline"
                      className={controlSize}
                      aria-label={`Try ${item.upload.file.name} again`}
                      onClick={() => {
                        change(item.id, { state: "waiting", error: undefined });
                        enqueue([item]);
                      }}
                    >
                      Try again
                    </Button>
                  )}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
