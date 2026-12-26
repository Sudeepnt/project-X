/** The media kit: one page of live numbers for sponsors and partners, and whether anyone can open it. */
import { Facts, Loaded, Section } from "@/components/kit";
import { platformLabel, Switch } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDay, formatNumber, formatPercent } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import { spath } from "./data";
import { brandPath } from "./links";
import { CopyButton, Go } from "./parts";
import type { FactSheet } from "./types";

export function FactSheetCard({ bid }: { bid: string }) {
  const kit = useApi<FactSheet>(spath(bid, "/media-kit"));
  const show = useAction((on: boolean) => api.put<{ public: boolean }>(spath(bid, "/media-kit"), { public: on }), {
    invalidate: [spath(bid, "/media-kit")],
    success: (r) => (r.public ? "Anyone with the link can open it" : "The page is closed"),
  });
  const turn = async (on: boolean) => {
    if (on) {
      const yes = await ask({
        title: "Show these numbers on a public page?",
        body: "Anyone with the link can see them. They stay up to date, and you can close the page at any time.",
        confirmLabel: "Show the page",
      });
      if (!yes) return;
    }
    show.mutate(on);
  };
  return (
    <Section title="Media kit" subtitle="One page of facts about you, for sponsors and partners. The numbers are live.">
      <Loaded query={kit} rows={3}>
        {(k) => (
          <div className="grid gap-6 lg:grid-cols-2">
            <div>
              {k.summary ? <p className="text-[14.5px]">{k.summary}</p> : null}
              {k.audience ? <p className="mt-1 text-[14px] text-text-2">{k.audience}</p> : null}
              <p className="mt-2 text-[13px] text-muted">
                The words come from <Go to={brandPath(bid)}>your brand</Go>.
              </p>
              <Facts
                rows={[
                  ["Customers", formatNumber(k.customers)],
                  ["Newsletter readers", formatNumber(k.newsletter_subscribers)],
                  ["People reached in 30 days", formatNumber(k.monthly_reach)],
                  ["Who react to a post", k.engagement_rate === null ? null : formatPercent(k.engagement_rate)],
                  ...k.channels.map((c): [string, string] => [
                    platformLabel(c.platform),
                    c.followers === null ? c.name : `${formatNumber(c.followers)} followers`,
                  ]),
                  ["As of", formatDay(k.as_of)],
                ]}
              />
            </div>
            <div className="self-start rounded-[14px] bg-fill-2 p-4">
              <div className="flex items-center justify-between gap-4">
                <div>
                  <p className="text-[14.5px] font-medium">Show it on a public page</p>
                  <p className="text-[13px] text-text-2">
                    {k.public ? "Anyone with the link can open it." : "Only your team can see it."}
                  </p>
                </div>
                <Switch
                  checked={k.public}
                  disabled={show.isPending}
                  onCheckedChange={turn}
                  label="Show the media kit on a public page"
                />
              </div>
              {k.public && k.public_url ? (
                <div className="mt-4 space-y-3">
                  <code className="block truncate rounded-[8px] bg-surface px-3 py-2 text-[13px] text-text-2">
                    {k.public_url}
                  </code>
                  <div className="flex flex-wrap items-center gap-3">
                    <CopyButton text={k.public_url} label="Copy the link" done="Link copied" />
                    <a
                      href={k.public_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-[14px] font-medium text-accent underline-offset-4 hover:underline"
                    >
                      See the page
                    </a>
                  </div>
                </div>
              ) : null}
            </div>
          </div>
        )}
      </Loaded>
    </Section>
  );
}
