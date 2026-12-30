import type { CookieOptionsWithName } from "@supabase/ssr";
import { serverEnv } from "@/lib/env";

/**
 * Login runs only on the server, so the session cookie can be HttpOnly and browser scripts
 * never see a token.
 */
export function sessionCookieOptions(): CookieOptionsWithName {
  const secure = serverEnv().APP_URL.startsWith("https://");
  return {
    // Browsers accept __Host- only over https and from this exact host, so another subdomain
    // can't plant a session here.
    name: secure ? "__Host-kos-session" : "kos-session",
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
  };
}
