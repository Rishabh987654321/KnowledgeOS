import type { CookieOptionsWithName } from "@supabase/ssr";
import { serverEnv } from "@/lib/env";

/**
 * Login runs only on the server, so the session cookie can be HttpOnly and browser scripts
 * never see a token.
 */
export function sessionCookieOptions(): CookieOptionsWithName {
  return {
    name: "kos-session",
    httpOnly: true,
    sameSite: "lax",
    secure: serverEnv().APP_URL.startsWith("https://"),
    path: "/",
  };
}
