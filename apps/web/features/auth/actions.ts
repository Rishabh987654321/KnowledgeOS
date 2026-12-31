"use server";

import { redirect } from "next/navigation";
import { serverEnv } from "@/lib/env";
import { createAuthClient } from "@/lib/supabase/server";
import { explain, field, MIN_PASSWORD } from "./password";
import { maySignUp } from "./signup-gate";

export type FormState = { error?: string; done?: boolean; email?: string };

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
  if (!maySignUp(field(form, "code"))) {
    return { error: "That invitation code isn't right. Ask the person who invited you.", email };
  }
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
