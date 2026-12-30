import { ApiError, readResponse, type Schemas } from "@/lib/api/client";

export type Citation = Schemas["CitationOut"];
export type CitationStatus = NonNullable<Schemas["MessageOut"]["citation_status"]>;

/** What the server sends while it answers. Described in docs/Api.md. */
export type ChatEvent =
  | { name: "status"; stage: "retrieving" | "reranking" | "generating" }
  | { name: "token"; text: string }
  | { name: "citations"; sources: Citation[] }
  | {
      name: "done";
      message_id: string;
      citation_status: CitationStatus;
      text: string;
      cut_short: boolean;
    }
  | {
      name: "error";
      error: { code: string; message: string; details?: { retry_after?: number } };
    };

/** Splits the stream into events. A network chunk can end anywhere, even inside a letter. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<ChatEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        const event = parseEvent(block);
        if (event) yield event;
      }
      if (done) return;
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}

function parseEvent(block: string): ChatEvent | null {
  let name = "";
  let data = "";
  for (const line of block.split("\n")) {
    if (line.startsWith("event: ")) name = line.slice(7);
    if (line.startsWith("data: ")) data += line.slice(6);
  }
  return name && data ? ({ ...JSON.parse(data), name } as ChatEvent) : null; // else a keep-alive
}

/**
 * Asks a question and reports events until the answer ends. Rejects with an ApiError when the
 * question was refused, when the answer failed, or when the connection broke.
 */
export async function askQuestion(
  path: string,
  question: Schemas["Question"],
  signal: AbortSignal,
  { onStart, onEvent }: { onStart: () => void; onEvent: (event: ChatEvent) => void },
): Promise<void> {
  const lost = new ApiError(0, "connection_lost", "The connection was lost. Try again");
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method: "POST",
      headers: { "content-type": "application/json", accept: "text/event-stream" },
      body: JSON.stringify(question),
      signal,
    });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new ApiError(0, "offline", "Can't reach the server. Check your connection and try again");
  }
  if (!response.ok || !response.body) await readResponse(response);
  onStart();
  try {
    for await (const event of readEvents(response.body!)) {
      if (event.name === "error") {
        const { code, message, details } = event.error;
        throw new ApiError(503, code, message, undefined, details?.retry_after);
      }
      onEvent(event);
      if (event.name === "done") return;
    }
  } catch (error) {
    throw signal.aborted || error instanceof ApiError ? error : lost;
  }
  throw lost;
}
