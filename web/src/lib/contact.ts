/** How to name someone in a list: their business, their name, their email, or what they are called where they wrote. */
interface Named {
  company?: string | null;
  name?: string | null;
  email?: string | null;
  handles?: Record<string, string> | null;
  /** The server's own answer, where it has one. */
  display?: string | null;
}

export function nameFor(c: Named, otherwise = "Someone without a name"): string {
  const handle = Object.values(c.handles ?? {}).find(Boolean);
  return c.company || c.name || c.email || c.display || (handle ? `@${handle}` : otherwise);
}
