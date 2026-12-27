/** Can search engines and AI assistants read the site: a score, what is missing, and what they are served. */
import { Check, CircleAlert } from "lucide-react";
import { Section, useTab } from "@/components/kit";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";
import { formatNumber, timeAgo } from "@/lib/format";
import { gpath, useAction, useApi } from "@/lib/queries";
import { Out } from "./parts";
import type { Site, Visibility } from "./types";
import { checkWord } from "./words";

/** Where to put a check right: the tab with the box for it. */
const WHERE: Record<string, "pages" | "look"> = {
  descriptions: "pages",
  page_titles: "pages",
  unique_titles: "pages",
  one_main_heading: "pages",
  enough_words: "pages",
  contact_details: "look",
};

export function SearchCard({ bid, site }: { bid: string; site: Site }) {
  const path = gpath(bid, "/visibility");
  const [, setTab] = useTab(["site", "pages", "look"]);
  const { data } = useApi<Visibility>(path);
  const run = useAction(() => api.post<Visibility>(gpath(bid, "/visibility/audit")), {
    invalidate: [path],
    success: "Checked again",
  });
  if (!data) return null;
  const checks = data.checks ?? [];
  const open = checks.filter((c) => !c.ok);
  const passed = checks.length - open.length;
  return (
    <Section
      title="Found on search"
      subtitle="Whether search engines and AI assistants can read your website."
      action={
        <Button size="sm" loading={run.isPending} onClick={() => run.mutate()}>
          {checks.length ? "Check again" : "Check now"}
        </Button>
      }
    >
      {checks.length ? (
        <>
          <p className="text-sm">
            <span className="text-[22px] font-semibold tabular">{formatNumber(data.score)}</span>
            <span className="text-muted-foreground"> out of 100</span>
            <span className="ms-3 text-[13px] text-muted-foreground">
              {formatNumber(passed)} of {formatNumber(checks.length)} checks pass
              {data.at ? `, checked ${timeAgo(data.at)}` : ""}
            </span>
          </p>
          {open.length ? (
            <ul className="mt-3 space-y-2">
              {open.map((c) => (
                <li key={c.check} className="flex items-start gap-2 text-sm">
                  <CircleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
                  <span className="min-w-0">
                    <span className="font-medium">{checkWord(c.check)}: not yet. </span>
                    <span className="text-foreground/80">{c.fix}</span>
                    {WHERE[c.check] ? (
                      <Button size="sm" variant="plain" onClick={() => setTab(WHERE[c.check] ?? "pages")}>
                        Do it here
                      </Button>
                    ) : null}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 flex items-center gap-2 text-sm text-success">
              <Check className="size-4" aria-hidden />
              Everything we check is in place.
            </p>
          )}
        </>
      ) : (
        <p className="text-sm text-muted-foreground">Not checked yet. It takes a moment.</p>
      )}
      {site.live_url ? (
        <p className="mt-4 flex flex-wrap gap-x-4 gap-y-1 border-t border-border pt-3 text-[13px] text-muted-foreground">
          <span>What machines are given:</span>
          <Out href={`${site.live_url}/sitemap.xml`}>The list of your pages</Out>
          <Out href={`${site.live_url}/llms.txt`}>The summary for AI assistants</Out>
          <Out href={`${site.live_url}/robots.txt`}>The rules for crawlers</Out>
        </p>
      ) : null}
    </Section>
  );
}
