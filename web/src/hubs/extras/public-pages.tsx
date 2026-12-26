/** Your public pages: numbers anyone may see, and where the pages of your campaigns live. */
import { useState } from "react";
import { Facts, Loaded, Section } from "@/components/kit";
import { Badge, Button, Field, Input } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatMoney, formatNumber, formatPercent } from "@/lib/format";
import { bpath, gpath, useAction, useApi } from "@/lib/queries";
import { CopyButton, extrasPaths, GoPath, Notice, Out, OwnerOnly, useIsOwner } from "./parts";
import type { ChosenNumbers, OpenNumbers } from "./types";

export function PublicTab({ bid }: { bid: string }) {
  const owner = useIsOwner(bid);
  const six = useApi<OpenNumbers>(bpath(bid, "/public-dashboard"));
  const chosen = useApi<ChosenNumbers>(gpath(bid, "/analytics/public-dashboard"));
  const profile = useApi<{ slug: string; public_base: string }>(bpath(bid, "/public-profile"));
  return (
    <>
      {owner ? null : (
        <div className="mb-4">
          <OwnerOnly />
        </div>
      )}
      <Section
        title="A few numbers you choose"
        subtitle="A simple page with the numbers you are proud of. Handy to link from your website."
      >
        <Loaded query={chosen} rows={3}>
          {(d) => <Chosen key={d.metrics.join()} bid={bid} d={d} owner={owner} />}
        </Loaded>
      </Section>
      <Section
        title="Your business in the open"
        subtitle="Six honest numbers, kept up to date by themselves. Some owners share these to be open about how they work."
      >
        <Loaded query={six} rows={3}>
          {(d) => <Six key={d.slug} bid={bid} d={d} owner={owner} />}
        </Loaded>
      </Section>
      <Section title="Pages of your campaigns">
        <Loaded query={profile} rows={1}>
          {(d) => (
            <div className="space-y-3 text-[14px]">
              <p className="text-text-2">
                Every page you make for a campaign has an address that starts with this. The start by itself isn't a
                page.
              </p>
              <p className="font-medium break-all">{d.public_base}/</p>
              <p>
                <GoPath path={areaPath(bid, "website", "campaigns")}>See and open those pages</GoPath>
              </p>
            </div>
          )}
        </Loaded>
      </Section>
    </>
  );
}

function Address({ url, on }: { url: string; on: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-3 text-[14px]">
      <span className="min-w-0 break-all">{url}</span>
      {on ? (
        <>
          <Out href={url}>Open the page</Out>
          <CopyButton text={url} label="Copy the address" done="Address copied" />
        </>
      ) : null}
    </div>
  );
}
const OnOff = ({ on }: { on: boolean }) =>
  on ? <Badge tone="good">Anyone can see it</Badge> : <Badge>Only you</Badge>;

function Chosen({ bid, d, owner }: { bid: string; d: ChosenNumbers; owner: boolean }) {
  const [picked, setPicked] = useState<string[]>(d.metrics);
  const same = picked.length === d.metrics.length && picked.every((k) => d.metrics.includes(k));
  const save = useAction(
    (enabled: boolean) => api.put(gpath(bid, "/analytics/public-dashboard"), { enabled, metrics: picked }),
    { invalidate: extrasPaths(bid, "/gtm/analytics/public-dashboard"), success: "Saved" },
  );
  const turn = async () => {
    if (d.enabled) return save.mutate(false);
    const names = d.choices.filter((c) => picked.includes(c.key)).map((c) => c.label);
    const sure = await ask({
      title: "Let anyone see these numbers?",
      body: `Anyone with the address can see: ${names.join("; ")}. You can turn it off again at any time.`,
      confirmLabel: "Make it public",
    });
    if (sure) save.mutate(true);
  };
  return (
    <div className="space-y-4">
      <OnOff on={d.enabled} />
      <fieldset disabled={!owner}>
        <legend className="mb-2 text-[14px] font-medium">What the page shows</legend>
        <ul className="divide-y divide-hairline rounded-[14px] ring-1 ring-hairline">
          {d.choices.map((c) => (
            <li key={c.key}>
              <label className="flex cursor-pointer items-center gap-3 px-4 py-2.5 text-[14px]">
                <input
                  type="checkbox"
                  className="size-4 accent-[var(--accent)]"
                  checked={picked.includes(c.key)}
                  onChange={(e) => setPicked(e.target.checked ? [...picked, c.key] : picked.filter((k) => k !== c.key))}
                />
                <span className="flex-1">{c.label}</span>
                <span className="tabular text-text-2">{c.value}</span>
              </label>
            </li>
          ))}
        </ul>
      </fieldset>
      <Address url={d.url} on={d.enabled} />
      {owner ? (
        <div className="flex flex-wrap gap-2">
          {d.enabled && !same ? (
            <Button
              variant="primary"
              disabled={!picked.length}
              loading={save.isPending}
              onClick={() => save.mutate(true)}
            >
              Save what it shows
            </Button>
          ) : null}
          <Button
            variant={d.enabled ? "secondary" : "primary"}
            disabled={!picked.length && !d.enabled}
            loading={save.isPending}
            onClick={turn}
          >
            {d.enabled ? "Take the page down" : "Make this page public"}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

function Six({ bid, d, owner }: { bid: string; d: OpenNumbers; owner: boolean }) {
  const [slug, setSlug] = useState(d.slug ?? "");
  const n = d.preview;
  const clean = slug
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  const save = useAction((enabled: boolean) => api.put(bpath(bid, "/public-dashboard"), { enabled, slug: clean }), {
    invalidate: extrasPaths(bid, "/public-dashboard"),
    success: "Saved",
  });
  const share = (v: number | null) =>
    v == null ? "Not enough yet" : <span className="whitespace-nowrap">{formatPercent(v)}</span>;
  return (
    <div className="space-y-4">
      <OnOff on={d.enabled} />
      <Facts
        rows={[
          ["Revenue this month", formatMoney(n.revenue_minor, n.currency)],
          ["Profit this month", formatMoney(n.profit_minor, n.currency)],
          ["Subscribers who left, 30 days", share(n.subscriber_churn_rate)],
          [
            "Your own minutes a day",
            n.founder_minutes_per_day == null ? "Not enough yet" : formatNumber(n.founder_minutes_per_day),
          ],
          ["What the AI costs a day", formatMoney(Math.round((n.compute_usd_per_day ?? 0) * 100), "USD")],
          ["The AI's work you approved unchanged", share(n.approved_without_edits)],
        ]}
      />
      {d.enabled ? null : (
        <Notice>Your profit is one of the six, and they can't be shown apart. For a choice, use the page above.</Notice>
      )}
      {owner ? (
        <Field
          label="The end of the address"
          hint={
            clean !== slug && clean
              ? `It becomes “${clean}”.`
              : d.enabled
                ? "The old address stops working when you change it."
                : undefined
          }
        >
          {(id) => <Input id={id} maxLength={60} value={slug} onChange={(e) => setSlug(e.target.value)} />}
        </Field>
      ) : null}
      <Address url={d.url} on={d.enabled} />
      {owner ? (
        <div className="flex flex-wrap gap-2">
          {d.enabled && clean !== d.slug ? (
            <Button variant="primary" disabled={!clean} loading={save.isPending} onClick={() => save.mutate(true)}>
              Save the address
            </Button>
          ) : null}
          <Button
            disabled={!clean}
            loading={save.isPending}
            onClick={async () => {
              if (d.enabled) return save.mutate(false);
              const sure = await ask({
                title: "Let anyone see all six numbers?",
                body: "Your revenue and profit are among them. Anyone with the address can see them, until you take the page down.",
                confirmLabel: "Make it public",
              });
              if (sure) save.mutate(true);
            }}
          >
            {d.enabled ? "Take the page down" : "Make this page public"}
          </Button>
        </div>
      ) : null}
    </div>
  );
}
