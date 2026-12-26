/** The calls more than one tab makes. */
import { toast } from "sonner";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import type { LiveState, Outcome, Site, SitesAnswer } from "./types";

export const sitesPath = (bid: string) => bpath(bid, "/product/sites");
export const sitePath = (bid: string, id: string, rest = "") => bpath(bid, `/product/sites/${id}${rest}`);

export const useSites = (bid: string) => useApi<SitesAnswer>(sitesPath(bid));
export const useLive = (bid: string, siteId: string) =>
  // A yes is carried out a few seconds later by the server: look again now and then.
  useApi<LiveState>(sitePath(bid, siteId, "/live"), { refetchInterval: 20_000 });

/** Save changes to the draft. Visitors see nothing until it is put live. */
export const useSaveSite = (bid: string, siteId: string, success = "Saved to your draft") =>
  useAction((body: Record<string, unknown>) => api.patch<Site>(sitePath(bid, siteId), body), {
    invalidate: [sitesPath(bid)],
    success,
  });

/** What an answer that may need a yes means, as one sentence. */
export function outcomeSay(o: Outcome, done: string): string {
  if (o.status === "running" || o.status === "executed") return done;
  if (o.status === "waiting_for_approval") return "Sent for your yes. Nothing changes until you say yes.";
  if (o.status === "blocked") return "Your rules stopped this. Nothing changed.";
  if (o.status === "shadow") return "This was a practice run only. Nothing changed.";
  if (o.status === "manual_task") return "This needs a person to finish it. Nothing changed yet.";
  return "Not done yet. Nothing changed.";
}

/** Ask to put the pages live. It is public, so it normally waits for the founder's yes. */
export const usePublish = (bid: string, siteId: string) =>
  useAction(() => api.post<Outcome>(sitePath(bid, siteId, "/publish")), {
    invalidate: [sitesPath(bid), bpath(bid, "/decisions")],
    onSuccess: (o) => {
      const say = outcomeSay(o, "Your website is live");
      if (o.status === "running" || o.status === "executed") toast.success(say);
      else toast.message(say);
    },
  });

/** The address people should use: the business's own domain once it is connected, else the free address. */
export function publicAddress(site: Site): string | null {
  const own =
    site.domains.find((d) => d.primary && d.status === "verified") ?? site.domains.find((d) => d.status === "verified");
  if (own && site.live_url) return `https://${own.hostname}`;
  return site.live_url;
}

/** The draft of one page, on the free address. */
export function draftPageUrl(site: Site, slug: string): string | null {
  if (!site.preview_url) return null;
  if (slug === "home") return site.preview_url;
  const [base, query] = site.preview_url.split("?");
  return `${base}/${slug}${query ? `?${query}` : ""}`;
}

/** Change the living site: the switch, one nudge, a setting, or the draft of a line. */
export const useLivePatch = (bid: string, siteId: string, success?: string) =>
  useAction((body: Record<string, unknown>) => api.patch<LiveState>(sitePath(bid, siteId, "/live"), body), {
    invalidate: [sitesPath(bid), bpath(bid, "/decisions")],
    success: (r) => (r.decision ? outcomeSay(r.decision, "Done") : (success ?? "Saved")),
  });
