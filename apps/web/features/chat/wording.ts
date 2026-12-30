import { ApiError, messageOf } from "@/lib/api/client";

/** "in about 2 minutes", or a clock time when it is further away. */
export function whenText(seconds: number, now = new Date()): string {
  if (seconds <= 90) return "in about a minute";
  if (seconds < 3600) return `in about ${Math.round(seconds / 60)} minutes`;
  const time = new Date(now.getTime() + seconds * 1000);
  const clock = time.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return time.getDate() === now.getDate() ? `at ${clock}` : `tomorrow at ${clock}`;
}

export function problemText(error: unknown): string {
  if (error instanceof ApiError && error.retryAfter) {
    if (error.code === "quota_exceeded") {
      const reason = error.message.split(". ")[0];
      return `${reason}. You can ask again ${whenText(error.retryAfter)}. Your documents still work.`;
    }
    if (error.code === "provider_quota_exceeded") {
      const when = whenText(error.retryAfter);
      return `The free AI models are busy or used up for now. Try again ${when}. Your documents still work.`;
    }
  }
  return messageOf(error);
}

const FAILURES: Record<string, string> = {
  interrupted: "The server stopped while writing this answer.",
  provider_quota_exceeded: "The free AI models were busy or used up.",
  provider_unavailable: "The AI model stopped responding.",
};

export function failedAnswerText(code: string | null, hasText: boolean): string {
  const reason = FAILURES[code ?? ""] ?? "Something went wrong on our side.";
  return hasText ? `${reason} This answer is incomplete.` : reason;
}
