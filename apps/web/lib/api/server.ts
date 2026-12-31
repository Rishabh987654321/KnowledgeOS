import "server-only";
import { serverEnv } from "@/lib/env";
import { accessToken } from "@/lib/supabase/server";
import { ApiError, readResponse } from "./client";

/** Calls the API from this server, as the signed-in user. */
export async function serverApi<T>(
  path: string,
  { method = "GET", token: given }: { method?: string; token?: string } = {},
): Promise<T> {
  const token = given ?? (await accessToken());
  if (!token) throw new ApiError(401, "unauthenticated", "Sign in to continue");
  const response = await fetch(new URL(`/api/v1${path}`, serverEnv().API_INTERNAL_URL), {
    method,
    headers: { authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  return readResponse<T>(response);
}
