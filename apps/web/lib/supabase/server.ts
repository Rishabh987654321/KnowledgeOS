import "server-only";
import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";
import { serverEnv } from "@/lib/env";
import { sessionCookieOptions } from "./options";

/** One client per request: it holds that request's session. */
export async function createAuthClient() {
  // Cookies first: that marks the page as per-request, so a build never needs these settings.
  const store = await cookies();
  const { SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY } = serverEnv();
  return createServerClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, {
    cookieOptions: sessionCookieOptions(),
    cookies: {
      getAll: () => store.getAll(),
      setAll(updates) {
        try {
          for (const { name, value, options } of updates) store.set(name, value, options);
        } catch {
          // Server Components can't write cookies. proxy.ts has already refreshed the session.
        }
      },
    },
  });
}

/**
 * The session's token, to send to the API. It is not proof of anything here: only the API's
 * check of the signature decides who the user is.
 */
export async function accessToken(): Promise<string | null> {
  const client = await createAuthClient();
  const { data } = await client.auth.getSession();
  return data.session?.access_token ?? null;
}
