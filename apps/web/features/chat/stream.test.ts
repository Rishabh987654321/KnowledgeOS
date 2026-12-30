import { afterEach, describe, expect, it, vi } from "vitest";
import { askQuestion, readEvents, type ChatEvent } from "./stream";

function body(...chunks: (string | Uint8Array)[]) {
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(typeof chunk === "string" ? encoder.encode(chunk) : chunk);
      }
      controller.close();
    },
  });
}

const event = (name: string, data: object) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
const question = { client_message_id: crypto.randomUUID(), message: "Hi" };

async function ask(response: Response, signal = new AbortController().signal) {
  vi.stubGlobal("fetch", vi.fn(async () => response));
  const seen: ChatEvent[] = [];
  const onStart = vi.fn();
  const result = askQuestion("/x", question, signal, { onStart, onEvent: (e) => seen.push(e) });
  const error = await result.then(
    () => null,
    (reason) => reason,
  );
  return { seen, onStart, error };
}

afterEach(() => vi.unstubAllGlobals());

describe("readEvents", () => {
  it("puts events together however the network cut them, even inside a letter", async () => {
    const bytes = new TextEncoder().encode(event("token", { text: "café\n\n€" }) + ": keep-alive\n\n");
    const seen = [];
    for await (const item of readEvents(body(...Array.from(bytes, (byte) => Uint8Array.of(byte))))) {
      seen.push(item);
    }
    expect(seen).toEqual([{ name: "token", text: "café\n\n€" }]);
  });
});

describe("askQuestion", () => {
  it("reports events until the answer is done", async () => {
    const done = { message_id: "m", citation_status: "verified", text: "Hi", cut_short: false };
    const { seen, onStart, error } = await ask(
      new Response(body(event("token", { text: "Hi" }), event("done", done))),
    );
    expect(error).toBeNull();
    expect(onStart).toHaveBeenCalledOnce();
    expect(seen.map((item) => item.name)).toEqual(["token", "done"]);
  });

  it("treats an answer that just ends as a lost connection", async () => {
    const { error } = await ask(new Response(body(event("token", { text: "Hi" }))));
    expect(error).toMatchObject({ code: "connection_lost" });
  });

  it("passes on why an answer failed, and when to come back", async () => {
    const failure = { code: "provider_quota_exceeded", message: "Busy", details: { retry_after: 90 } };
    const { error } = await ask(new Response(body(event("error", { error: failure }))));
    expect(error).toMatchObject({ code: "provider_quota_exceeded", retryAfter: 90 });
  });

  it("says a refused question never started", async () => {
    const refusal = { error: { code: "quota_exceeded", message: "No more", request_id: "r" } };
    const { onStart, error } = await ask(
      Response.json(refusal, { status: 429, headers: { "retry-after": "60" } }),
    );
    expect(onStart).not.toHaveBeenCalled();
    expect(error).toMatchObject({ code: "quota_exceeded", retryAfter: 60 });
  });
});
