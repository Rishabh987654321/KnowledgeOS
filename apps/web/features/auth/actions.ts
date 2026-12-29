"use server";

import type { AuthError } from "@supabase/supabase-js";
import { redirect } from "next/navigation";
import { serverEnv } from "@/lib/env";
import { createAuthClient } from "@/lib/supabase/server";

export type FormState = { error?: string; done?: boolean; email?: string };

const MIN_PASSWORD = 10;

const MESSAGES: Record<string, string> = {
  invalid_credentials: "That email and password don't match. Try again or reset your password.",
  email_not_confirmed: "Confirm your email first. We sent you a link when you signed up.",
  weak_password: "Choose a stronger password.",
  same_password: "Choose a password you haven't used here before.",
  signup_disabled: "New accounts are by invitation only right now.",
  email_address_invalid: "Check that email address and try again.",
  email_address_not_authorized: "We can't send email to that address yet. Contact support.",
  over_email_send_rate_limit: "Too many emails were sent. Wait a while, then try again.",
  over_request_rate_limit: "Too many attempts. Wait a few minutes, then try again.",
};

function explain(error: AuthError): string {
  return MESSAGES[error.code ?? ""] ?? "That didn't work. Try again in a moment.";
}

function field(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

/** Only known pages, so a crafted link can't send someone to another site after login. */
function destination(form: FormData): string {
  return field(form, "next") === "/invite" ? "/invite" : "/start";
}

export async function logIn(_: FormState, form: FormData): Promise<FormState> {
  const email = field(form, "email").trim();
  const client = await createAuthClient();
  const { error } = await client.auth.signInWithPassword({
    email,
    password: field(form, "password"),
  });
  if (error) return { error: explain(error), email };
  redirect(destination(form));
}

export async function signUp(_: FormState, form: FormData): Promise<FormState> {
  const email = field(form, "email").trim();
  const password = field(form, "password");
  if (password.length < MIN_PASSWORD) {
    return { error: `Use at least ${MIN_PASSWORD} characters for your password.`, email };
  }
  const client = await createAuthClient();
  const { data, error } = await client.auth.signUp({
    email,
    password,
    options: { emailRedirectTo: `${serverEnv().APP_URL}/auth/callback` },
  });
  if (error && error.code !== "user_already_exists") return { error: explain(error), email };
  if (data.session) redirect(destination(form));
  // The same answer whether or not the address already has an account.
  return { done: true, email };
}

export async function requestReset(_: FormState, form: FormData): Promise<FormState> {
  const email = field(form, "email").trim();
  const client = await createAuthClient();
  const { error } = await client.auth.resetPasswordForEmail(email, {
    redirectTo: `${serverEnv().APP_URL}/auth/callback/recovery`,
  });
  if (error) return { error: explain(error), email };
  return { done: true, email };
}

export async function setPassword(_: FormState, form: FormData): Promise<FormState> {
  const password = field(form, "password");
  if (password.length < MIN_PASSWORD) {
    return { error: `Use at least ${MIN_PASSWORD} characters for your password.` };
  }
  const client = await createAuthClient();
  const { error } = await client.auth.updateUser({ password });
  if (error) return { error: explain(error) };
  // A reset may follow a stolen password, so end every other session.
  await client.auth.signOut({ scope: "others" });
  redirect("/start");
}

export async function logOut(): Promise<void> {
  const client = await createAuthClient();
  await client.auth.signOut({ scope: "local" });
  redirect("/login");
}
