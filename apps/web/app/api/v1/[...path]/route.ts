import { proxyToApi } from "@/lib/api-proxy";
import { serverEnv } from "@/lib/env";
import { accessToken } from "@/lib/supabase/server";

function handler(request: Request): Promise<Response> {
  return proxyToApi(request, serverEnv().API_INTERNAL_URL, accessToken);
}

export { handler as DELETE, handler as GET, handler as PATCH, handler as POST, handler as PUT };
