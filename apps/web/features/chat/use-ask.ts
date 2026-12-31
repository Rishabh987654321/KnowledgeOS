"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api/client";
import { chatPath, createConversation, messagesKey, questionsLeftKey, type Message } from "./api";
import { askQuestion, type ChatEvent, type Citation, type CitationStatus } from "./stream";

/** The answer being written now. It gives way to the saved one as soon as that has loaded. */
export type Live = {
  clientId: string;
  question: string;
  stage: "sending" | Extract<ChatEvent, { name: "status" }>["stage"];
  text: string;
  finished?: { id: string; status: CitationStatus; cutShort: boolean; citations: Citation[] };
};

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export function useAsk(
  slug: string,
  initialId: string | null,
  { onCreated, onRefused }: { onCreated: (id: string) => void; onRefused: (text: string) => void },
) {
  const client = useQueryClient();
  const [live, setLive] = useState<Live | null>(null);
  const [problem, setProblem] = useState<unknown>(null);
  const [announcement, setAnnouncement] = useState("");
  const running = useRef<AbortController | null>(null);
  const conversationId = useRef(initialId);

  // Leaving the page stops the answer. What was written is kept on the server.
  useEffect(() => () => running.current?.abort(), []);

  /** Shows what the server saved. After a stop it needs a moment to save it. */
  const settle = useCallback(
    async (id: string, clientId: string) => {
      for (let attempt = 0; attempt < 10; attempt++) {
        try {
          const page = await api<{ items: Message[] }>(`${chatPath(slug, id)}/messages?limit=10`);
          const question = page.items.find((message) => message.client_message_id === clientId);
          const answer = page.items.find((message) => message.reply_to === question?.id);
          if (answer && answer.status !== "streaming") break;
        } catch {
          break;
        }
        await wait(300);
      }
      await Promise.all([
        client.invalidateQueries({ queryKey: messagesKey(slug, id) }),
        client.invalidateQueries({ queryKey: ["org", slug, "conversations"] }),
      ]);
    },
    [client, slug],
  );

  const ask = useCallback(
    async (question: string, collectionId: string, retryOf?: string) => {
      if (running.current) return;
      const controller = new AbortController();
      running.current = controller;
      const clientId = retryOf ?? crypto.randomUUID();
      const update = (change: (now: Live) => Partial<Live>) =>
        setLive((now) => now && { ...now, ...change(now) });
      let started = false;
      let citations: Citation[] = [];
      setProblem(null);
      setAnnouncement("Working on an answer");
      setLive({ clientId, question, stage: "sending", text: "" });
      try {
        conversationId.current ??= (await createConversation(slug)).id;
        controller.signal.throwIfAborted();
        await askQuestion(
          `${chatPath(slug, conversationId.current)}/messages/stream`,
          {
            client_message_id: clientId,
            message: question,
            collection_ids: collectionId ? [collectionId] : null,
          },
          controller.signal,
          {
            onStart: () => {
              started = true;
              if (!initialId) onCreated(conversationId.current!);
            },
            onEvent: (event) => {
              if (event.name === "status") update(() => ({ stage: event.stage }));
              if (event.name === "token") {
                update((now) => ({ stage: "generating", text: now.text + event.text }));
              }
              if (event.name === "citations") citations = event.sources;
              if (event.name === "done") {
                const { message_id: id, citation_status: status, cut_short: cutShort } = event;
                update(() => ({ text: event.text, finished: { id, status, cutShort, citations } }));
                setAnnouncement("Answer ready");
              }
            },
          },
        );
      } catch (error) {
        if (controller.signal.aborted) {
          setAnnouncement("Answer stopped");
          if (!started) onRefused(question);
        } else {
          // A failure the server saved is shown with the answer. Only add what that can't say.
          const saved = started && error instanceof ApiError && error.code !== "connection_lost";
          if (!saved || error.retryAfter) setProblem(error);
          setAnnouncement(started ? "The answer failed" : "");
          // Refused, so nothing was saved: give the text back.
          if (!started && !retryOf) onRefused(question);
        }
      }
      void client.invalidateQueries({ queryKey: questionsLeftKey(slug) });
      if (conversationId.current && started) await settle(conversationId.current, clientId);
      running.current = null;
      setLive(null);
    },
    [client, initialId, onCreated, onRefused, settle, slug],
  );

  return { live, problem, announcement, ask, stop: () => running.current?.abort() };
}
