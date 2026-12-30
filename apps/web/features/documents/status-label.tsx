import { CircleAlert, CircleCheck, Clock, LoaderCircle, Upload } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Status } from "./api";

export const STATUSES: Record<Status, { label: string; icon: typeof Clock; tone: string }> = {
  pending_upload: { label: "Uploading", icon: Upload, tone: "text-text-muted" },
  queued: { label: "Queued", icon: Clock, tone: "text-text-muted" },
  processing: { label: "Processing", icon: LoaderCircle, tone: "text-text-muted" },
  ready: { label: "Ready", icon: CircleCheck, tone: "text-success" },
  failed: { label: "Failed", icon: CircleAlert, tone: "text-danger" },
};

export function StatusLabel({ status }: { status: Status }) {
  const { label, icon: Icon, tone } = STATUSES[status];
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap", tone)}>
      <Icon size={16} strokeWidth={1.5} aria-hidden /> {label}
    </span>
  );
}
