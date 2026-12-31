"use client";

import { Check } from "lucide-react";
import Link from "next/link";
import { useSyncExternalStore } from "react";
import { controlSize } from "@/components/form";
import { Button, buttonVariants } from "@/components/ui/button";
import { useWorkspace } from "@/features/workspace/context";
import type { Schemas } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import { workspacePath } from "@/lib/workspace-address";

type Done = Schemas["FirstSteps"];
type Step = { key: keyof Done; title: string; text: string; action: string; path: string };

const STEPS: Step[] = [
  {
    key: "collection",
    title: "Create a collection",
    text: "It groups documents and decides who can read them.",
    action: "Create",
    path: "knowledge",
  },
  {
    key: "document",
    title: "Add a document",
    text: "PDF, Word, Excel, text or Markdown. It is ready after a short while.",
    action: "Upload",
    path: "documents",
  },
  {
    key: "question",
    title: "Ask a question",
    text: "Then click a number in the answer to see where it comes from.",
    action: "Ask",
    path: "chat",
  },
  {
    key: "teammate",
    title: "Invite someone",
    text: "You choose what they may do.",
    action: "Invite",
    path: "team",
  },
];

const listeners = new Set<() => void>();
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};

/** Shown until everything is done or the person hides it, which this browser remembers. */
export function useFirstSteps(done?: Done) {
  const { workspace, isAdmin } = useWorkspace();
  const key = `first-steps-hidden:${workspace.slug}`;
  const hidden = useSyncExternalStore(
    subscribe,
    () => localStorage.getItem(key) !== null,
    () => true,
  );
  const steps = STEPS.filter((step) => isAdmin || step.key !== "teammate");
  const open = done && workspace.role !== "viewer" && !hidden && steps.some((step) => !done[step.key]);
  return {
    steps: open ? steps : null,
    hide: () => {
      localStorage.setItem(key, "yes");
      listeners.forEach((listener) => listener());
    },
  };
}

export function FirstSteps({ steps, done, onHide }: { steps: Step[]; done: Done; onHide: () => void }) {
  const { slug } = useWorkspace().workspace;
  const next = steps.find((step) => !done[step.key]);
  const finished = steps.filter((step) => done[step.key]).length;
  return (
    <section aria-labelledby="first-steps" className="overflow-hidden rounded-xl border bg-surface">
      <div className="flex items-center justify-between gap-4 py-2 pr-2 pl-4">
        <h2 id="first-steps" className="text-base font-medium">
          First steps{" "}
          <span className="ml-2 text-sm font-normal text-text-muted">
            {finished} of {steps.length} done
          </span>
        </h2>
        <Button variant="ghost" className={cn(controlSize, "text-text-muted")} onClick={onHide}>
          Hide
        </Button>
      </div>
      <div aria-hidden className="h-0.5 bg-surface-active">
        <div className="grow-x h-full bg-text" style={{ width: `${(finished / steps.length) * 100}%` }} />
      </div>
      <ol className="divide-y">
        {steps.map((step, index) => (
          <li key={step.key} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
            <span
              className={cn(
                "flex size-6 shrink-0 items-center justify-center rounded-full border text-xs tabular-nums",
                done[step.key] ? "border-transparent bg-text text-background" : "text-text-muted",
              )}
            >
              {done[step.key] ? <Check aria-label="Done" size={14} /> : index + 1}
            </span>
            <span className="min-w-0 flex-1 basis-48">
              <span className={cn("block font-medium", done[step.key] && "text-text-muted")}>{step.title}</span>
              {!done[step.key] && <span className="block text-text-muted">{step.text}</span>}
            </span>
            {!done[step.key] && (
              <Link
                href={workspacePath(slug, step.path)}
                aria-label={`${step.action}: ${step.title}`}
                className={cn(buttonVariants({ variant: step === next ? "default" : "outline" }), controlSize)}
              >
                {step.action}
              </Link>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
