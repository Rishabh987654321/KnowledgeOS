import { proxyToApi } from "@/lib/api-proxy";
import { apiInternalUrl } from "@/lib/env";

function handler(request: Request): Promise<Response> {
  return proxyToApi(request, apiInternalUrl());
}

export { handler as DELETE, handler as GET, handler as PATCH, handler as POST, handler as PUT };
