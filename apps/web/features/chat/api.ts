"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Schemas } from "@/lib/api/client";
import { useList, useOrgChange } from "@/lib/api/queries";
import { notify } from "@/lib/notify";

export type Conversation = Schemas["ConversationOut"];
export type Message = Schemas["MessageOut"];

export const chatPath = (slug: string, id: string) => `/orgs/${slug}/conversations/${id}`;
export const messagesKey = (slug: string, id: string) => ["org", slug, `conversations/${id}/messages`];

export type Rating = NonNullable<Message["feedback"]>;

export const useConversations = (slug: string, q = "") =>
  useList<Conversation>(slug, "conversations", { filters: { q }, keepOld: true });

/** Changes with every question, so `useAsk` reloads it. */
export const questionsLeftKey = (slug: string) => ["org", slug, "questions-left"];
export const useQuestionsLeft = (slug: string) =>
  useQuery({
    queryKey: questionsLeftKey(slug),
    queryFn: () => api<Schemas["QuestionsLeft"]>(`/orgs/${slug}/questions-left`),
    retry: false,
  });

export const useSuggestions = (slug: string, collectionId: string) =>
  useQuery({
    queryKey: ["org", slug, "suggested-questions", collectionId],
    queryFn: () =>
      api<Schemas["Suggestion"][]>(
        `/orgs/${slug}/suggested-questions${collectionId && `?collection_id=${collectionId}`}`,
      ),
    retry: false,
  });

export function useRate(slug: string, id: string, messageId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (value: Rating | null) =>
      api<void>(`${chatPath(slug, id)}/messages/${messageId}/feedback`, "PUT", { value }),
    onSuccess: async (_, value) => {
      if (value) notify("Thanks for the rating");
      // Waited for, so that the button doesn't flicker back.
      await client.invalidateQueries({ queryKey: messagesKey(slug, id) });
    },
  });
}

/** Newest first. An answer being written elsewhere, in another tab for example, keeps reloading. */
export const useMessages = (slug: string, id: string | null) =>
  useList<Message>(slug, `conversations/${id}/messages`, {
    enabled: id !== null,
    reloadWhile: (message) => message.status === "streaming",
  });

export const useConversation = (slug: string, id: string | null) =>
  useQuery({
    queryKey: ["org", slug, "conversations", id],
    queryFn: () => api<Conversation>(chatPath(slug, id!)),
    enabled: id !== null,
    retry: false,
  });

export const createConversation = (slug: string) =>
  api<Conversation>(`/orgs/${slug}/conversations`, "POST");

export const useRename = (slug: string, id: string) =>
  useOrgChange(slug, (title: string) => api<Conversation>(chatPath(slug, id), "PATCH", { title }), "Chat renamed");

export const useRemove = (slug: string, id: string) =>
  useOrgChange(slug, () => api<void>(chatPath(slug, id), "DELETE"), "Chat deleted");

/** Never cached: access is checked again each time a source is opened. */
export const useSource = (slug: string, id: string, messageId: string, sourceId: string) =>
  useQuery({
    queryKey: ["org", slug, "conversations", id, messageId, sourceId],
    queryFn: () =>
      api<Schemas["SourceOut"]>(`${chatPath(slug, id)}/messages/${messageId}/sources/${sourceId}`),
    staleTime: 0,
    gcTime: 0,
    retry: false,
  });
