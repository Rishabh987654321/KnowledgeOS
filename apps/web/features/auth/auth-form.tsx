"use client";

import { useActionState, type ReactNode } from "react";
import { Field, FormError, SubmitButton } from "@/components/form";
import type { FormState } from "./actions";

type Props = {
  action: (state: FormState, form: FormData) => Promise<FormState>;
  submit: string;
  askEmail?: boolean;
  password?: "current" | "new";
  askCode?: boolean;
  next?: string;
  done?: ReactNode;
};

export function AuthForm({ action, submit, askEmail = true, password, askCode, next, done }: Props) {
  const [state, run, pending] = useActionState(action, {});
  if (state.done) {
    return (
      <div role="status" className="space-y-2">
        <h2 className="text-base font-medium">Check your email</h2>
        <p className="text-text-muted">{done}</p>
      </div>
    );
  }
  return (
    <form action={run} className="space-y-4">
      {next && <input type="hidden" name="next" value={next} />}
      {askEmail && (
        <Field
          id="email"
          label="Email"
          type="email"
          autoComplete="email"
          defaultValue={state.email}
          required
        />
      )}
      {password && (
        <Field
          id="password"
          label={password === "new" ? "New password" : "Password"}
          type="password"
          autoComplete={`${password}-password`}
          hint={password === "new" ? "At least 10 characters" : undefined}
          minLength={password === "new" ? 10 : undefined}
          required
        />
      )}
      {askCode && (
        <Field
          id="code"
          label="Invitation code"
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          hint="From the person who told you about this demo"
          required
        />
      )}
      <FormError>{state.error}</FormError>
      <SubmitButton pending={pending} className="w-full">
        {submit}
      </SubmitButton>
    </form>
  );
}
