"use client";

import { useQuery } from "@tanstack/react-query";
import { api, type Schemas } from "@/lib/api/client";
import { useList, useOrgChange } from "@/lib/api/queries";

export type Conversation = Schemas["ConversationOut"];
export type Message = Schemas["MessageOut"];

export const chatPath = (slug: string, id: string) => `/orgs/${slug}/conversations/${id}`;
export const messagesKey = (slug: string, id: string) => ["org", slug, `conversations/${id}/messages`];

export const useConversations = (slug: string) => useList<Conversation>(slug, "conversations");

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
  useOrgChange(slug, (title: string) => api<Conversation>(chatPath(slug, id), "PATCH", { title }));

export const useRemove = (slug: string, id: string) =>
  useOrgChange(slug, () => api<void>(chatPath(slug, id), "DELETE"));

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
