"use client";

import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";

export const RELOAD_MS = 3000;

type Page<T> = { items: T[]; next_cursor?: string | null };

/** A paged list inside one organization. Empty filters are left out. */
export function useList<T>(
  slug: string,
  resource: string,
  {
    filters = {},
    enabled = true,
    reloadWhile,
  }: {
    filters?: Record<string, string>;
    enabled?: boolean;
    /** Keep reloading every few seconds while any item matches. */
    reloadWhile?: (item: T) => boolean;
  } = {},
) {
  return useInfiniteQuery({
    queryKey: ["org", slug, resource, filters],
    queryFn: ({ pageParam }) => {
      const query = new URLSearchParams({ limit: "50" });
      for (const [name, value] of Object.entries(filters)) if (value) query.set(name, value);
      if (pageParam) query.set("cursor", pageParam);
      return api<Page<T>>(`/orgs/${slug}/${resource}?${query}`);
    },
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor ?? null,
    enabled,
    retry: false,
    refetchInterval: ({ state }) =>
      reloadWhile && state.data?.pages.some((page) => page.items.some(reloadWhile))
        ? RELOAD_MS
        : false,
  });
}

/** A change inside one organization. Its data reloads afterwards, whether it worked or not. */
export function useOrgChange<Input, Output = void>(
  slug: string,
  change: (input: Input) => Promise<Output>,
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSettled: () => client.invalidateQueries({ queryKey: ["org", slug] }),
  });
}
