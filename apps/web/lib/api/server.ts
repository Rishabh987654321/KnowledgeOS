import "server-only";
import { serverEnv } from "@/lib/env";
import { accessToken } from "@/lib/supabase/server";
import { ApiError, readResponse } from "./client";

/** Calls the API while rendering a page, as the signed-in user. */
export async function serverApi<T>(path: string): Promise<T> {
  const token = await accessToken();
  if (!token) throw new ApiError(401, "unauthenticated", "Sign in to continue");
  const response = await fetch(new URL(`/api/v1${path}`, serverEnv().API_INTERNAL_URL), {
    headers: { authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  return readResponse<T>(response);
}
