import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
import { contentPolicy } from "@/lib/content-policy";
import { serverEnv } from "@/lib/env";
import { sessionCookieOptions } from "@/lib/supabase/options";

const SIGNED_IN_ONLY = ["/org", "/onboarding", "/start", "/reset-password", "/account"];

/** Sets the content policy, refreshes the session before pages and API calls run, and sends signed-out people to log in. */
export async function proxy(request: NextRequest) {
  const { APP_URL, STORAGE_URL, SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY } = serverEnv();
  const nonce = crypto.randomUUID();
  const policy = contentPolicy({
    nonce,
    storageUrl: STORAGE_URL,
    https: APP_URL.startsWith("https://"),
    development: process.env.NODE_ENV === "development",
  });
  // Next.js reads the nonce from here and puts it on its own scripts. Set, so never the client's.
  request.headers.set("content-security-policy", policy);
  request.headers.set("x-nonce", nonce);
  let response = NextResponse.next({ request });

  const client = createServerClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, {
    cookieOptions: sessionCookieOptions(),
    cookies: {
      getAll: () => request.cookies.getAll(),
      setAll(updates, headers) {
        for (const { name, value } of updates) request.cookies.set(name, value);
        response = NextResponse.next({ request });
        for (const { name, value, options } of updates) response.cookies.set(name, value, options);
        for (const [name, value] of Object.entries(headers)) response.headers.set(name, value);
      },
    },
  });
  const { data } = await client.auth.getClaims();

  const { pathname } = request.nextUrl;
  const needsLogin = SIGNED_IN_ONLY.some((p) => pathname === p || pathname.startsWith(`${p}/`));
  if (needsLogin && !data?.claims) {
    const redirect = NextResponse.redirect(new URL("/login", request.url));
    for (const cookie of response.cookies.getAll()) redirect.cookies.set(cookie);
    return redirect;
  }
  response.headers.set("content-security-policy", policy);
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|api/v1/health/).*)"],
};
