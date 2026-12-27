/** Your address: the free address, and the business's own domain with the records that connect it. */
import { useState } from "react";
import { FormSheet, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { ApiError, api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { useAction } from "@/lib/queries";
import { sitePath, sitesPath } from "./data";
import { CopyButton, Notice, Out, Pill } from "./parts";
import type { Domain, Site } from "./types";
import { domainWord } from "./words";

export function AddressTab({ bid, site }: { bid: string; site: Site }) {
  const [adding, setAdding] = useState(false);
  const connect = (
    <Button variant="primary" onClick={() => setAdding(true)}>
      Connect a domain you own
    </Button>
  );
  return (
    <>
      <Section title="Your free address" subtitle="Always works, with or without a domain of your own.">
        {site.live_url ? (
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
            <Out href={site.live_url} className="break-all">
              {site.live_url.replace(/^https?:\/\//, "")}
            </Out>
            <CopyButton text={site.live_url} label="Copy address" />
          </p>
        ) : (
          <p className="text-sm text-muted-foreground">
            Not live yet. Your website gets its address when you put it live.
          </p>
        )}
      </Section>

      <Section
        title="Your own domain"
        subtitle="Buy it anywhere you like: we never sell domains or add to their price."
        action={site.domains.length ? connect : undefined}
        flush
      >
        {site.domains.length ? (
          <ul className="divide-y divide-border border-t border-border">
            {site.domains.map((d) => (
              <DomainRow key={d.id} bid={bid} site={site} domain={d} />
            ))}
          </ul>
        ) : (
          <EmptyState
            title="No domain connected"
            body="Your website works on the free address above. Connect your own when you are ready."
            action={connect}
          />
        )}
      </Section>
      <AddDomain bid={bid} site={site} open={adding} onClose={() => setAdding(false)} />
    </>
  );
}

function DomainRow({ bid, site, domain: d }: { bid: string; site: Site; domain: Domain }) {
  const [say, setSay] = useState<string | null>(null);
  const check = useAction(
    () =>
      api.post<Domain>(sitePath(bid, site.id, `/domains/${d.id}/verify`)).catch((e) => {
        // The lookup can fail for reasons that have nothing to do with the records.
        if (e instanceof ApiError && e.status >= 500) {
          setSay("We could not check right now. Try again in a few minutes.");
        }
        throw e;
      }),
    {
      invalidate: [sitesPath(bid)],
      onSuccess: (r) =>
        setSay(
          r.status === "verified" ? "Connected. Your website now answers on this domain." : (r.last_error ?? null),
        ),
    },
  );
  const remove = useAction(() => api.delete(sitePath(bid, site.id, `/domains/${d.id}`)), {
    invalidate: [sitesPath(bid)],
    success: "Domain removed",
  });
  const connected = d.status === "verified";
  const message = say ?? d.last_error;
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="text-sm font-medium break-all">{d.hostname}</span>
          <Pill word={domainWord(d.status)} />
          {d.primary ? <Badge tone="accent">Main address</Badge> : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {!connected ? (
            <Button size="sm" variant="primary" loading={check.isPending} onClick={() => check.mutate()}>
              Check now
            </Button>
          ) : null}
          <Button
            size="sm"
            variant="ghost"
            loading={remove.isPending}
            onClick={async () => {
              const yes = await ask({
                title: `Remove ${d.hostname}?`,
                body: connected
                  ? "Your website stops answering on this domain within a minute. The free address keeps working."
                  : "You can connect it again later. It will get a new proof record.",
                confirmLabel: "Remove domain",
                destructive: true,
              });
              if (yes) remove.mutate();
            }}
          >
            Remove
          </Button>
        </div>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">
        {d.checked_at ? `Last checked ${timeAgo(d.checked_at)}.` : "Not checked yet."}
      </p>
      {message ? (
        <Notice tone={connected ? "good" : "warning"} className="mt-3 mb-0">
          {message}
        </Notice>
      ) : null}

      {!connected ? (
        <div className="mt-3">
          <p className="text-sm font-medium">Add these records where you bought the domain</p>
          <p className="text-[13px] text-muted-foreground">
            Look for "DNS" or "DNS records" in your account there. Then press Check now. A change can take up to an hour
            to be seen.
          </p>
          <ul className="mt-2 space-y-2">
            {d.dns_records.map((r) => (
              <li key={`${r.type}-${r.name}`} className="rounded-xl bg-muted px-3.5 py-3">
                <p className="text-[13px] font-medium">{r.why}</p>
                <dl className="mt-1.5 space-y-1 text-[13px]">
                  <Rec label="Type" value={r.type} />
                  <Rec label="Name" value={r.name} copy />
                  <Rec label="Value" value={r.value} copy />
                </dl>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </li>
  );
}

function Rec({ label, value, copy }: { label: string; value: string; copy?: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-x-2">
      <dt className="w-12 shrink-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 flex-1 font-mono text-xs break-all">{value}</dd>
      {copy ? <CopyButton text={value} what={`the ${label.toLowerCase()}`} /> : null}
    </div>
  );
}

function AddDomain({ bid, site, open, onClose }: { bid: string; site: Site; open: boolean; onClose: () => void }) {
  const [hostname, setHostname] = useState("");
  const add = useAction(() => api.post<Domain>(sitePath(bid, site.id, "/domains"), { hostname: hostname.trim() }), {
    invalidate: [sitesPath(bid)],
    success: "Domain added. Now add its two records.",
    onSuccess: () => {
      setHostname("");
      onClose();
    },
  });
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Connect a domain you own"
      subtitle="Nothing changes for visitors until the domain is checked and connected."
      submit="Add domain"
      pending={add.isPending}
      disabled={hostname.trim().length < 4}
      onSubmit={() => add.mutate()}
    >
      <Field
        label="Domain"
        hint="For example www.yourbusiness.com. Only the owner of the business can connect a domain."
      >
        {(id) => (
          <Input
            id={id}
            autoFocus
            inputMode="url"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={253}
            value={hostname}
            onChange={(e) => setHostname(e.target.value)}
          />
        )}
      </Field>
    </FormSheet>
  );
}
