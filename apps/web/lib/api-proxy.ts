/**
 * The only way the browser reaches the API. Forwards to one fixed origin, with allowed headers
 * only, and streams both ways. The token comes from the session cookie, never from the browser.
 */
const PREFIX = "/api/v1/";
const REQUEST_HEADERS = ["accept", "accept-language", "content-type"];
const RESPONSE_HEADERS = ["content-type", "retry-after", "x-request-id"];
const SAFE_METHODS = new Set(["GET", "HEAD"]);

function errorResponse(status: number, code: string, message: string): Response {
  const requestId = `web_${crypto.randomUUID().replaceAll("-", "")}`;
  return Response.json(
    { error: { code, message, request_id: requestId, details: {} } },
    { status, headers: { "cache-control": "no-store", "x-request-id": requestId } },
  );
}

function pick(source: Headers, names: string[]): Headers {
  const picked = new Headers();
  for (const name of names) {
    const value = source.get(name);
    if (value !== null) picked.set(name, value);
  }
  return picked;
}

function isSameOrigin(request: Request): boolean {
  const origin = request.headers.get("origin");
  const host = request.headers.get("host");
  if (!origin || !host || !URL.canParse(origin)) return false;
  return new URL(origin).host === host;
}

export async function proxyToApi(
  request: Request,
  apiBaseUrl: string,
  getToken: () => Promise<string | null> = async () => null,
): Promise<Response> {
  const hasBody = !SAFE_METHODS.has(request.method);
  if (hasBody && !isSameOrigin(request)) {
    return errorResponse(403, "origin_not_allowed", "This request came from another site");
  }

  const incoming = new URL(request.url);
  const target = new URL(apiBaseUrl);
  // Assigning pathname can't change the host, and resolves any "..", so check the result.
  target.pathname = incoming.pathname;
  target.search = incoming.search;
  if (!target.pathname.startsWith(PREFIX)) {
    return errorResponse(404, "not_found", "Not found");
  }

  const forwarded = pick(request.headers, REQUEST_HEADERS);
  const token = await getToken();
  if (token) forwarded.set("authorization", `Bearer ${token}`);

  const init: RequestInit & { duplex?: "half" } = {
    method: request.method,
    headers: forwarded,
    redirect: "manual",
    cache: "no-store",
    signal: request.signal,
  };
  if (hasBody && request.body) {
    init.body = request.body;
    init.duplex = "half";
  }

  let response: Response;
  try {
    response = await fetch(target, init);
  } catch {
    return errorResponse(503, "api_unavailable", "The API can't be reached right now");
  }

  const headers = pick(response.headers, RESPONSE_HEADERS);
  // no-transform: compressing a live answer would hold its words back.
  headers.set("cache-control", "no-store, no-transform");
  headers.set("x-accel-buffering", "no");
  return new Response(response.body, { status: response.status, headers });
}
