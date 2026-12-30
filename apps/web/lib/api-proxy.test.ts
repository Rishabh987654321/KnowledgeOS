import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, describe, expect, it } from "vitest";
import { proxyToApi } from "./api-proxy";

// A real local server, so headers, bodies and streaming are tested for real.
let server: Server | undefined;

async function api(handler: (req: IncomingMessage, res: ServerResponse) => void): Promise<string> {
  server = createServer(handler);
  await new Promise<void>((resolve) => server?.listen(0, "127.0.0.1", resolve));
  return `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
}

afterEach(() => {
  server?.closeAllConnections();
  server?.close();
  server = undefined;
});

const WEB = "http://web.test";
const sameOrigin = { host: "web.test", origin: WEB };

describe("proxyToApi", () => {
  it("forwards the path, query and only allowed headers", async () => {
    let seen: IncomingMessage | undefined;
    const base = await api((req, res) => {
      seen = req;
      res.setHeader("x-request-id", "req_1");
      res.setHeader("set-cookie", "a=b");
      res.setHeader("server", "secret-version");
      res.end("{}");
    });
    const response = await proxyToApi(
      new Request(`${WEB}/api/v1/items?limit=5`, {
        headers: { accept: "application/json", cookie: "session=x", authorization: "Bearer forged" },
      }),
      base,
    );
    expect(seen?.url).toBe("/api/v1/items?limit=5");
    expect(seen?.headers.accept).toBe("application/json");
    expect(seen?.headers.cookie).toBeUndefined();
    expect(seen?.headers.authorization).toBeUndefined();
    expect(response.headers.get("x-request-id")).toBe("req_1");
    expect(response.headers.get("set-cookie")).toBeNull();
    expect(response.headers.get("server")).toBeNull();
    expect(response.headers.get("cache-control")).toBe("no-store, no-transform");
  });

  it("sends the session's token, not one supplied by the browser", async () => {
    let seen: string | undefined;
    const base = await api((req, res) => {
      seen = req.headers.authorization;
      res.end("{}");
    });
    const headers = { authorization: "Bearer forged" };
    await proxyToApi(new Request(`${WEB}/api/v1/x`, { headers }), base, async () => "real");
    expect(seen).toBe("Bearer real");
  });

  it("passes API errors through with their status and body", async () => {
    const base = await api((_, res) => {
      res.writeHead(429, { "retry-after": "7", "content-type": "application/json" });
      res.end('{"error":{"code":"rate_limited"}}');
    });
    const response = await proxyToApi(new Request(`${WEB}/api/v1/x`), base);
    expect(response.status).toBe(429);
    expect(response.headers.get("retry-after")).toBe("7");
    expect(await response.json()).toEqual({ error: { code: "rate_limited" } });
  });

  it("delivers the first chunk before the API has finished", async () => {
    let finish = () => {};
    const base = await api((_, res) => {
      res.writeHead(200, { "content-type": "text/event-stream" });
      res.write("first");
      finish = () => res.end("last");
    });
    const response = await proxyToApi(new Request(`${WEB}/api/v1/stream`), base);
    const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
    expect((await reader.read()).value).toBe("first");
    finish();
    expect((await reader.read()).value).toBe("last");
  });

  it("closes the API's connection when the reader leaves", async () => {
    let closed: () => void;
    const left = new Promise<void>((resolve) => (closed = resolve));
    const base = await api((_, res) => {
      res.writeHead(200, { "content-type": "text/event-stream" });
      res.write("first");
      res.on("close", () => closed());
    });
    const response = await proxyToApi(new Request(`${WEB}/api/v1/stream`), base);
    const reader = response.body!.getReader();
    await reader.read();
    await reader.cancel();
    await left;
  });

  it("sends the body of a same-origin change", async () => {
    let body = "";
    const base = await api((req, res) => {
      req.on("data", (chunk) => (body += chunk));
      req.on("end", () => res.writeHead(201).end());
    });
    const response = await proxyToApi(
      new Request(`${WEB}/api/v1/x`, { method: "POST", headers: sameOrigin, body: '{"a":1}' }),
      base,
    );
    expect(response.status).toBe(201);
    expect(body).toBe('{"a":1}');
  });

  it.each([
    ["another site", { host: "web.test", origin: "https://evil.test" }],
    ["no origin", { host: "web.test" }],
    ["a null origin", { host: "web.test", origin: "null" }],
  ])("refuses a change from %s", async (_, headers) => {
    let called = false;
    const base = await api((_, res) => {
      called = true;
      res.end();
    });
    for (const method of ["POST", "PUT", "PATCH", "DELETE"]) {
      const request = new Request(`${WEB}/api/v1/x`, { method, headers });
      const response = await proxyToApi(request, base);
      expect(response.status).toBe(403);
      expect((await response.json()).error.code).toBe("origin_not_allowed");
    }
    expect(called).toBe(false);
  });

  it.each(["/api/v1/../../internal", "/api/v1/%2e%2e/%2e%2e/internal", "//evil.test/api/v1/x"])(
    "can't be steered outside the API prefix by %s",
    async (path) => {
      let called = false;
      const base = await api((_, res) => {
        called = true;
        res.end();
      });
      const response = await proxyToApi(new Request(WEB + path), base);
      expect(response.status).toBe(404);
      expect(called).toBe(false);
    },
  );

  it("returns the standard error when the API is down", async () => {
    const response = await proxyToApi(new Request(`${WEB}/api/v1/x`), "http://127.0.0.1:1");
    expect(response.status).toBe(503);
    const { error } = await response.json();
    expect(error.code).toBe("api_unavailable");
    expect(error.request_id).toBe(response.headers.get("x-request-id"));
  });
});
