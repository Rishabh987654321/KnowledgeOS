"use client";

import { useMutation } from "@tanstack/react-query";
import { CircleCheck } from "lucide-react";
import { Field, FormError, Select, SubmitButton } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { api, messageOf } from "@/lib/api/client";

export function ContactForm() {
  const send = useMutation({
    mutationFn: (form: FormData) => api<void>("/contact", "POST", Object.fromEntries(form)),
  });
  if (send.isSuccess) {
    return (
      <div role="status" className="rise space-y-3 rounded-xl border bg-surface p-6">
        <CircleCheck aria-hidden strokeWidth={1.5} className="size-8 text-success" />
        <h2 className="text-xl font-medium">Message sent</h2>
        <p className="text-base text-text-muted">
          Thank you. The answer will come to the email address you gave.
        </p>
        <Button variant="outline" className="h-11 md:h-9" onClick={() => send.reset()}>
          Send another message
        </Button>
      </div>
    );
  }
  return (
    <form
      className="space-y-5 rounded-xl border bg-surface p-5 md:p-6"
      onSubmit={(event) => {
        event.preventDefault();
        send.mutate(new FormData(event.currentTarget));
      }}
    >
      <div className="grid gap-5 sm:grid-cols-2">
        <Field id="name" label="Your name" autoComplete="name" maxLength={80} required />
        <Field id="email" label="Email" type="email" autoComplete="email" maxLength={254} required />
      </div>
      <Select id="topic" label="What is it about?">
        <option value="question">A question</option>
        <option value="problem">Something doesn&apos;t work</option>
        <option value="privacy">My data or privacy</option>
        <option value="other">Something else</option>
      </Select>
      <div className="space-y-2">
        <Label htmlFor="message">Message</Label>
        <textarea
          id="message"
          name="message"
          required
          minLength={10}
          maxLength={4000}
          rows={6}
          aria-describedby="message-hint"
          className="field-sizing-content min-h-36 w-full rounded-lg border border-input bg-transparent px-2.5 py-2 text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:text-sm dark:bg-input/30"
        />
        <p id="message-hint" className="text-xs text-text-muted">
          Please don&apos;t include passwords or confidential details.
        </p>
      </div>
      {/* People never see this field. Programs that fill in every field give themselves away. */}
      <div hidden>
        <label>
          Leave this empty
          <input name="website" tabIndex={-1} autoComplete="off" />
        </label>
      </div>
      <FormError>{send.error && messageOf(send.error)}</FormError>
      <SubmitButton pending={send.isPending} className="px-5">
        {send.isPending ? "Sending" : "Send message"}
      </SubmitButton>
    </form>
  );
}
