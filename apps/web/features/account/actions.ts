"use server";

import { redirect } from "next/navigation";
import { explain, field, MIN_PASSWORD } from "@/features/auth/password";
import { ApiError, type Schemas } from "@/lib/api/client";
import { serverApi } from "@/lib/api/server";
import { createAuthClient } from "@/lib/supabase/server";

export type AccountState = { error?: string; done?: number };

/** Someone who finds an open computer doesn't know the password, so these two ask for it. */
async function confirmPassword(password: string) {
  const client = await createAuthClient();
  const { data } = await client.auth.getClaims();
  const email = data?.claims.email;
  if (!email) redirect("/login");
  const { data: fresh, error } = await client.auth.signInWithPassword({ email, password });
  if (error?.code === "invalid_credentials") return { client, error: "That isn't your current password." };
  if (error || !fresh.session) return { client, error: explain(error) };
  return { client, token: fresh.session.access_token };
}

export async function changePassword(state: AccountState, form: FormData): Promise<AccountState> {
  const password = field(form, "new-password");
  if (password.length < MIN_PASSWORD) {
    return { error: `Use at least ${MIN_PASSWORD} characters for your new password.` };
  }
  const { client, error: refused } = await confirmPassword(field(form, "current-password"));
  if (refused) return { error: refused };
  const { error } = await client.auth.updateUser({ password });
  if (error) return { error: explain(error) };
  await client.auth.signOut({ scope: "others" });
  return { done: (state.done ?? 0) + 1 };
}

export async function deleteAccount(_: AccountState, form: FormData): Promise<AccountState> {
  const { client, token, error } = await confirmPassword(field(form, "password"));
  if (!token) return { error };
  let result: Schemas["AccountDeleted"];
  try {
    result = await serverApi("/auth/me", { method: "DELETE", token });
  } catch (failure) {
    const known = failure instanceof ApiError && failure.status === 409;
    return { error: known ? failure.message : "That didn't work, and nothing was deleted. Try again in a moment." };
  }
  await client.auth.signOut({ scope: "local" });
  redirect(result.login_deleted ? "/goodbye" : "/goodbye?login=kept");
}
