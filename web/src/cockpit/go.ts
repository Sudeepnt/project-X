/** An address with its question-mark part ("/b/1/money?tab=invoices") as the two things a link needs. */
export function target(href: string): { to: string; search?: Record<string, string> } {
  const [to, query] = href.split("?");
  if (!query) return { to: to as string };
  return { to: to as string, search: Object.fromEntries(new URLSearchParams(query)) };
}
