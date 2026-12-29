import "server-only";
import { NextResponse } from "next/server";
import { serverEnv } from "@/lib/env";
import { createAuthClient } from "@/lib/supabase/server";

/** Handles the link in an email: swaps its one-time code for a session. */
export async function finishEmailLink(request: Request, goTo: string, failed: string) {
  const code = new URL(request.url).searchParams.get("code");
  const { APP_URL } = serverEnv();
  if (code) {
    const client = await createAuthClient();
    const { error } = await client.auth.exchangeCodeForSession(code);
    if (!error) return NextResponse.redirect(new URL(goTo, APP_URL));
  }
  return NextResponse.redirect(new URL(failed, APP_URL));
}
