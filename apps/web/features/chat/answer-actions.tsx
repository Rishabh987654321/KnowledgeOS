"use client";

import { Copy, ThumbsDown, ThumbsUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { notify } from "@/lib/notify";
import { messageOf } from "@/lib/api/client";
import { useRate, type Message, type Rating } from "./api";
import { copyText } from "./citations";

const RATINGS: { value: Rating; label: string; icon: typeof ThumbsUp }[] = [
  { value: "helpful", label: "Helpful", icon: ThumbsUp },
  { value: "not_helpful", label: "Not helpful", icon: ThumbsDown },
];

export function AnswerActions({ slug, chatId, message }: { slug: string; chatId: string; message: Message }) {
  const rate = useRate(slug, chatId, message.id);
  const rating = rate.isPending ? rate.variables : message.feedback;

  async function copy() {
    try {
      await navigator.clipboard.writeText(copyText(message.content, message.citations));
      notify("Answer copied");
    } catch {
      // The browser refused. The text can still be selected by hand.
    }
  }

  return (
    <div className="-ml-2 flex flex-wrap items-center gap-1 text-text-muted">
      <Button variant="ghost" className="size-11 md:size-9" aria-label="Copy answer" title="Copy" onClick={copy}>
        <Copy aria-hidden strokeWidth={1.5} />
      </Button>
      {RATINGS.map(({ value, label, icon: Icon }) => (
        <Button
          key={value}
          variant="ghost"
          className="size-11 md:size-9 aria-pressed:text-text"
          aria-label={label}
          title={label}
          aria-pressed={rating === value}
          disabled={rate.isPending}
          onClick={() => rate.mutate(rating === value ? null : value)}
        >
          <Icon aria-hidden strokeWidth={1.5} fill={rating === value ? "currentColor" : "none"} />
        </Button>
      ))}
      <p role="alert" className={rate.error ? "text-danger" : "sr-only"}>
        {rate.error && messageOf(rate.error)}
      </p>
    </div>
  );
}
