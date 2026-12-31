"use client";

import { keepPreviousData, useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { notify } from "@/lib/notify";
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
    keepOld = false,
  }: {
    filters?: Record<string, string>;
    enabled?: boolean;
    /** Keep reloading every few seconds while any item matches. */
    reloadWhile?: (item: T) => boolean;
    /** Show the last results until those for a new filter arrive. */
    keepOld?: boolean;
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
    placeholderData: keepOld ? keepPreviousData : undefined,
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
  /** Told to the person once it worked. */
  done?: string | ((input: Input) => string),
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSuccess: (_, input) => {
      if (done) notify(typeof done === "string" ? done : done(input));
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["org", slug] }),
  });
}
