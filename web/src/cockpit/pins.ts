/**
 * The few areas a person keeps in their menu. Kept per person in this browser (localStorage) for now: the
 * day the server keeps a person's preferences, only this file changes.
 */
import { useCallback, useSyncExternalStore } from "react";
import { useMe } from "@/lib/queries";

export const MAX_PINS = 6;
const key = (userId: string) => `px-pins-${userId}`;
const listeners = new Set<() => void>();
const cache = new Map<string, { raw: string | null; ids: string[] }>();
const EMPTY: string[] = [];

function read(userId: string | undefined): string[] {
  if (!userId) return EMPTY;
  let raw: string | null = null;
  try {
    raw = localStorage.getItem(key(userId));
  } catch {
    return EMPTY;
  }
  const hit = cache.get(userId);
  if (hit && hit.raw === raw) return hit.ids;
  let ids: string[] = [];
  try {
    const parsed = JSON.parse(raw ?? "[]") as unknown;
    if (Array.isArray(parsed)) ids = parsed.filter((x): x is string => typeof x === "string").slice(0, MAX_PINS);
  } catch {
    ids = [];
  }
  cache.set(userId, { raw, ids });
  return ids;
}

function write(userId: string, ids: string[]) {
  try {
    localStorage.setItem(key(userId), JSON.stringify(ids));
  } catch {
    // A browser that refuses storage simply has no pins.
  }
  for (const l of listeners) l();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  // Another tab of the same person changed them.
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

/** Pin or unpin; answers "full" when there is no room for one more. */
export function togglePin(userId: string, id: string): "pinned" | "unpinned" | "full" {
  const now = read(userId);
  if (now.includes(id)) {
    write(
      userId,
      now.filter((x) => x !== id),
    );
    return "unpinned";
  }
  if (now.length >= MAX_PINS) return "full";
  write(userId, [...now, id]);
  return "pinned";
}

export function usePins() {
  const userId = useMe().data?.user?.id;
  const pins = useSyncExternalStore(
    subscribe,
    () => read(userId),
    () => EMPTY,
  );
  const toggle = useCallback((id: string) => (userId ? togglePin(userId, id) : "full"), [userId]);
  return { pins, toggle, isPinned: (id: string) => pins.includes(id) };
}
