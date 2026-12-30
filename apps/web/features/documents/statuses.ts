import { CircleAlert, CircleCheck, Clock, LoaderCircle, Upload } from "lucide-react";
import type { Status } from "./api";

export const STATUSES: Record<Status, { label: string; icon: typeof Clock; tone: string }> = {
  pending_upload: { label: "Uploading", icon: Upload, tone: "text-text-muted" },
  queued: { label: "Queued", icon: Clock, tone: "text-text-muted" },
  processing: { label: "Processing", icon: LoaderCircle, tone: "text-text-muted" },
  ready: { label: "Ready", icon: CircleCheck, tone: "text-success" },
  failed: { label: "Failed", icon: CircleAlert, tone: "text-danger" },
};
