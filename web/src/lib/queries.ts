import {
  keepPreviousData,
  type QueryKey,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useParams } from "@tanstack/react-router";
import { toast } from "sonner";
import { ApiError, api, errorMessage } from "./api";
import type { Me } from "./types";

/** Read any endpoint with caching, background refresh and retries handled by React Query. */
export function useApi<T>(
  path: string | null,
  options?: {
    /** Milliseconds, or a function of what came back last (look often only while something is under way). */
    refetchInterval?: number | ((data: T | undefined) => number | false);
    enabled?: boolean;
    /** Leave the last answer on screen while the next address loads (typing in a search box). */
    keep?: boolean;
  },
) {
  const every = options?.refetchInterval;
  return useQuery<T>({
    queryKey: [path],
    queryFn: () => api.get<T>(path as string),
    enabled: !!path && options?.enabled !== false,
    refetchInterval: typeof every === "function" ? (q) => every(q.state.data) : every,
    placeholderData: options?.keep ? keepPreviousData : undefined,
  });
}

/**
 * A list that may be longer than one answer. Follows `next_cursor` when the server sends one and works
 * unchanged when it doesn't, so a screen never silently stops at the first two hundred rows.
 * `path` may already carry filters ("/x?status=open"); `key` names the array in the answer ("items").
 */
export function useList<T>(path: string | null, key = "items", options?: { refetchInterval?: number }) {
  const q = useInfiniteQuery({
    queryKey: [path, "list"],
    enabled: !!path,
    refetchInterval: options?.refetchInterval,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => {
      const p = path as string;
      const more = pageParam ? `${p.includes("?") ? "&" : "?"}cursor=${encodeURIComponent(pageParam)}` : "";
      return api.get<Record<string, unknown>>(p + more);
    },
    getNextPageParam: (last) => (last.next_cursor as string | null | undefined) ?? null,
  });
  const pages = q.data?.pages;
  return {
    rows: pages
      ? pages.flatMap((p) => (Array.isArray(p) ? (p as T[]) : ((p[key] as T[] | undefined) ?? [])))
      : undefined,
    /** The first answer whole, for totals and other fields beside the list. */
    first: pages?.[0],
    error: q.error,
    refetch: () => q.refetch(),
    hasMore: !!q.hasNextPage,
    more: () => q.fetchNextPage(),
    loadingMore: q.isFetchingNextPage,
  };
}

/**
 * A write that refreshes what it touched. `invalidate` lists path prefixes to refetch afterwards;
 * errors surface as a toast with the server's own plain-language message.
 */
export function useAction<TVars = void, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
  options?: {
    invalidate?: string[];
    success?: string | ((r: TResult) => string);
    onSuccess?: (r: TResult) => void;
    /** The screen shows what went wrong itself, next to the thing: no notice in the corner as well. */
    quiet?: boolean;
  },
) {
  const qc = useQueryClient();
  return useMutation<TResult, Error, TVars>({
    mutationFn: fn,
    onSuccess: (result) => {
      for (const prefix of options?.invalidate ?? []) {
        qc.invalidateQueries({ predicate: (q) => String((q.queryKey as QueryKey)[0] ?? "").startsWith(prefix) });
      }
      const message = typeof options?.success === "function" ? options.success(result) : options?.success;
      if (message) toast.success(message);
      options?.onSuccess?.(result);
    },
    onError: (error) => {
      if (options?.quiet) return;
      // Plan limits (HTTP 402) come with a way forward, not just a "no".
      if (error instanceof ApiError && error.status === 402) {
        const bid = window.location.pathname.match(/^\/b\/([^/]+)/)?.[1];
        toast.error(errorMessage(error), {
          action: bid
            ? { label: "See plans", onClick: () => window.location.assign(`/b/${bid}/settings?tab=plan`) }
            : undefined,
        });
        return;
      }
      toast.error(errorMessage(error));
    },
  });
}

export const useMe = () =>
  useQuery<Me>({ queryKey: ["/api/v1/auth/me"], queryFn: () => api.get<Me>("/api/v1/auth/me"), staleTime: 60_000 });

export const bpath = (bid: string, path: string) => `/api/v1/b/${bid}${path}`;
export const gpath = (bid: string, path: string) => `/api/v1/b/${bid}/gtm${path}`;

/** The current business id from the URL (/b/$bid/...). */
export function useBid(): string {
  return (useParams({ strict: false }) as { bid: string }).bid;
}

/** Whether this person may open a department's records ("strategy"); none means the whole business. */
export function useSees(bid: string, department?: string): boolean {
  const only = useMe().data?.businesses.find((b) => b.id === bid)?.areas;
  return !only?.length || (!!department && only.includes(department));
}

/** The money a business counts in. */
export function useCurrency(bid: string): string {
  return useMe().data?.businesses.find((b) => b.id === bid)?.currency ?? "USD";
}
