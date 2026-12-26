/** The first tab: is there a website, is it live, and the one button that puts it live. */
import { Sparkles } from "lucide-react";
import { Facts, Section, useTab } from "@/components/kit";
import { Badge, Button, Card, EmptyState, Select } from "@/components/ui";
import { formatDate, formatNumber, timeAgo } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { gpath, useApi } from "@/lib/queries";
import { publicAddress, useLivePatch, usePublish } from "./data";
import { FirstSite } from "./first-site";
import { contactLink, sitePath } from "./links";
import { More } from "./more-ways";
import { CopyButton, Go, LogoImage, Notice, Out, OutButton, Pill, WaitingNote } from "./parts";
import { SearchCard } from "./search";
import type { Contact, Site, Ways } from "./types";
import { siteWord, wayWord } from "./words";

export function SiteTab({
  bid,
  site,
  sites,
  ways,
  themes,
}: {
  bid: string;
  site?: Site;
  sites: Site[];
  ways?: Ways;
  themes?: Record<string, string>;
}) {
  if (!site) return <FirstSite bid={bid} ways={ways} themes={themes} />;
  return (
    <>
      {sites.length > 1 ? <WhichSite bid={bid} site={site} sites={sites} /> : null}
      <Status bid={bid} site={site} />
      <RememberVisitors bid={bid} site={site} />
      <More bid={bid} site={site} ways={ways} />
      <LatestMessages bid={bid} />
      <SearchCard bid={bid} site={site} />
    </>
  );
}

/* ------------------------------------------------------------------ more than one website */

function WhichSite({ bid, site, sites }: { bid: string; site: Site; sites: Site[] }) {
  const navigate = useNavigate();
  return (
    <Notice>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span id="which-site">This business has more than one website. You are looking at:</span>
        <Select
          aria-labelledby="which-site"
          value={site.id}
          className="w-auto max-w-full"
          onChange={(e) => navigate({ to: sitePath(bid, e.target.value) as string })}
        >
          {sites.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} ({siteWord(s.status).label.toLowerCase()})
            </option>
          ))}
        </Select>
      </div>
    </Notice>
  );
}

/* ------------------------------------------------------------------ the website and its one button */

function Status({ bid, site }: { bid: string; site: Site }) {
  const [, setTab] = useTab(["site", "living", "pages", "look", "address"]);
  const publish = usePublish(bid, site.id);
  const live = site.status === "published";
  const address = publicAddress(site);
  const waiting = site.pending_decision_id;
  const warnings = site.warnings ?? [];
  return (
    <Card className="mb-5 p-5 sm:p-6">
      <div className="flex flex-wrap items-start gap-4">
        <LogoImage svg={site.settings?.logo ?? ""} size={52} alt={`Logo of ${site.name}`} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[19px] font-semibold tracking-[-0.02em]">
              {live ? "Your website is live" : "Your website is a draft"}
            </h2>
            <Pill word={waiting ? { label: "Waiting for your yes", tone: "warning" } : siteWord(site.status)} />
            {site.live?.on ? (
              <button type="button" onClick={() => setTab("living")} className="rounded-full">
                <Badge tone="accent">
                  <Sparkles className="me-1 size-3" aria-hidden />
                  Living site on
                </Badge>
              </button>
            ) : null}
          </div>
          {live && address ? (
            <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[14px]">
              <Out href={address} className="break-all">
                {address.replace(/^https?:\/\//, "")}
              </Out>
              <CopyButton text={address} label="Copy address" />
            </p>
          ) : (
            <p className="mt-1 max-w-2xl text-[14px] text-text-2">
              Nobody finds it yet. Read it through, change what you like, then put it live.
            </p>
          )}
          {live ? (
            <p className="mt-1 text-[13px] text-muted">
              Visitors see the version you last put live. What you change afterwards stays in your draft until you put
              it live too.
            </p>
          ) : null}
        </div>
      </div>

      {waiting ? (
        <div className="mt-4">
          <WaitingNote bid={bid} id={waiting}>
            {live ? "Your changes go live when you say yes." : "Your website goes live when you say yes."}
          </WaitingNote>
        </div>
      ) : null}
      {warnings.length ? (
        <Notice tone="warning" className="mt-4">
          <p className="font-medium">Worth a look before it goes live</p>
          <ul className="mt-1 list-disc space-y-0.5 ps-5">
            {warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </Notice>
      ) : null}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Button variant="primary" loading={publish.isPending} disabled={!!waiting} onClick={() => publish.mutate()}>
          {live ? "Put changes live" : "Put it live"}
        </Button>
        {site.preview_url ? <OutButton href={site.preview_url}>See the draft</OutButton> : null}
        {live && address ? <OutButton href={address}>Open website</OutButton> : null}
        <Button variant="ghost" onClick={() => setTab("pages")}>
          Change the words
        </Button>
      </div>
      <p className="mt-2 text-[13px] text-muted">
        Going live is public, so it always waits for the owner's yes, and it can be undone.
      </p>

      <div className="mt-4 border-t border-hairline pt-2">
        <Facts
          rows={[
            ["Look", site.themes?.[site.theme] ?? site.theme],
            ["How it was made", wayWord(site.way)],
            ["Pages", formatNumber(site.pages.length)],
            [
              "Live since",
              site.published_at
                ? formatDate(site.published_at, { day: "numeric", month: "long", year: "numeric" })
                : null,
            ],
            ["Times put live", site.version ? formatNumber(site.version) : null],
          ]}
        />
      </div>
    </Card>
  );
}

/* ------------------------------------------------------------------ let it remember visitors */

/** The next step once a site is live: one button that makes it remember each visitor. Gone once it is on. */
function RememberVisitors({ bid, site }: { bid: string; site: Site }) {
  const [, setTab] = useTab(["site", "living"]);
  const patch = useLivePatch(bid, site.id);
  if (site.status !== "published" || !site.live || site.live.on) return null;
  return (
    <Card className="mb-5 p-5 sm:p-6">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <div className="min-w-0 flex-1 basis-72">
          <h2 className="flex items-center gap-2 text-[17px] font-semibold tracking-[-0.02em]">
            <Sparkles className="size-4 text-accent" aria-hidden />
            Bring visitors back
          </h2>
          <p className="mt-1 max-w-2xl text-[14px] text-text-2">
            Most people look and leave. Your website can remember what each visitor read about, welcome them back and
            offer one button to ask for it. You approve the exact words first.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary" loading={patch.isPending} onClick={() => patch.mutate({ on: true })}>
            Turn it on
          </Button>
          <Button variant="ghost" onClick={() => setTab("living")}>
            See what they would see
          </Button>
        </div>
      </div>
    </Card>
  );
}

/* ------------------------------------------------------------------ the latest messages */

function LatestMessages({ bid }: { bid: string }) {
  const [, setTab] = useTab(["site", "messages"]);
  const { data } = useApi<{ items: Contact[] }>(gpath(bid, "/contacts?source=website&limit=3"));
  const items = data?.items ?? [];
  if (!data) return null;
  return (
    <Section
      title="Latest messages from your website"
      flush
      action={
        items.length ? (
          <Button size="sm" variant="ghost" onClick={() => setTab("messages")}>
            See all
          </Button>
        ) : undefined
      }
    >
      {items.length ? (
        <ul className="divide-y divide-hairline border-t border-hairline">
          {items.map((c) => (
            <li key={c.id}>
              <Go
                {...contactLink(bid, c.id)}
                className="block px-5 py-3 hover:bg-fill-2 focus-visible:bg-fill-2 focus-visible:outline-none"
              >
                <span className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <span className="text-[14px] font-medium">{c.name || c.email || "Someone"}</span>
                  <span className="text-[12.5px] text-muted">{timeAgo(c.last_activity_at ?? c.created_at)}</span>
                </span>
                <span className="mt-0.5 line-clamp-2 block text-[13px] text-text-2">
                  {c.attributes?.website_message || "No message text."}
                </span>
              </Go>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState
          title="No messages yet"
          body="When someone fills in the contact form on your website, their message shows here."
        />
      )}
    </Section>
  );
}
