import { cn } from "@/lib/utils";
import type { Stage, Status } from "./api";
import { STATUSES } from "./statuses";

const STAGES: Record<Stage, string> = {
  validate: "checking the file",
  scan: "checking the file",
  parse: "reading the text",
  chunk: "splitting into sections",
  embed: "preparing for search",
  index: "saving",
};

export function StatusLabel({ status, stage, still }: { status: Status; stage?: Stage | null; still?: boolean }) {
  const { label: name, icon: Icon, tone } = STATUSES[status];
  const label = stage ? `${name}: ${STAGES[stage]}` : name;
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap", tone)}>
      <Icon
        size={16}
        strokeWidth={1.5}
        aria-hidden
        className={status === "processing" && !still ? "animate-spin" : undefined}
      /> {label}
    </span>
  );
}
