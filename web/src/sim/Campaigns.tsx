/** Change one campaign or channel and see it beside carrying on as now: stop it, halve it, double it, or fund it. */
import { Megaphone } from "lucide-react";
import { useId, useState } from "react";
import { Loaded, MoneyInput } from "@/components/kit";
import { Button, EmptyState } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { formatMoney, formatPercent } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, useApi } from "@/lib/queries";
import type { Asking } from "./data";
import type { Source } from "./types";

interface Sources {
  currency: string;
  items: Source[];
}

function Row({ s, currency, busy, onTry }: { s: Source; currency: string; busy: boolean; onTry: (a: Asking) => void }) {
  const id = useId();
  const [extra, setExtra] = useState<number | null>(null);
  const change = (words: string, settings: Record<string, unknown>) =>
    onTry({ text: words, what: { campaign: { changes: [{ source: s.key, ...settings }] } } });
  return (
    <li className="border-t border-border px-5 py-4 first:border-t-0">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <span className="min-w-0 break-words text-sm font-medium">{s.name}</span>
        <span className="tabular text-[13px] text-muted-foreground">{formatPercent(s.share, 0)} of new contacts</span>
      </div>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden>
        <div className="h-full rounded-full bg-brand" style={{ width: `${Math.round(s.share * 100)}%` }} />
      </div>
      {s.cost_per_lead_minor ? (
        <p className="mt-1.5 text-xs text-muted-foreground">
          {formatMoney(s.spend_per_month_minor, currency)} a month on ads,{" "}
          {formatMoney(s.cost_per_lead_minor, currency)} for each lead
        </p>
      ) : null}
      {s.data === "thin" ? (
        <p className="mt-1.5 text-xs text-muted-foreground">Only a few contacts so far, so this is a rough guide.</p>
      ) : null}
      <div className="mt-2.5 flex flex-wrap gap-1.5">
        <Button size="sm" disabled={busy} onClick={() => change(`Stop ${s.name}`, { scale: 0 })}>
          Stop it
        </Button>
        <Button size="sm" disabled={busy} onClick={() => change(`Halve ${s.name}`, { scale: 0.5 })}>
          Halve it
        </Button>
        <Button size="sm" disabled={busy} onClick={() => change(`Double ${s.name}`, { scale: 2 })}>
          Double it
        </Button>
      </div>
      {s.cost_per_lead_minor ? (
        <form
          className="mt-2.5 flex max-w-sm items-end gap-1.5"
          onSubmit={(e) => {
            e.preventDefault();
            if (extra && extra > 0)
              change(`${formatMoney(extra, currency)} more a month on ${s.name}`, { extra_spend_monthly_minor: extra });
          }}
        >
          <div className="min-w-0 flex-1">
            <label htmlFor={id} className="mb-1 block text-xs text-muted-foreground">
              More ad money a month
            </label>
            <MoneyInput id={id} currency={currency} value={extra} onChange={setExtra} />
          </div>
          <Button size="md" type="submit" disabled={busy || !extra || extra <= 0}>
            Try it
          </Button>
        </form>
      ) : null}
    </li>
  );
}

export function Campaigns({ bid, busy, onTry }: { bid: string; busy: boolean; onTry: (a: Asking) => void }) {
  const query = useApi<Sources>(bpath(bid, "/strategy/engine/campaigns"));
  return (
    <Loaded query={query} rows={3}>
      {(data) => {
        const measured = (data.items ?? []).filter((s) => s.data !== "none");
        if (!measured.length)
          return (
            <EmptyState
              icon={<Megaphone className="size-6" />}
              title="Nothing measured yet"
              body="Once a campaign or a channel has brought in contacts, you can try stopping or growing it here before you do it for real."
              action={
                <Link to={areaPath(bid, "campaigns") as string} className="text-sm font-medium text-link">
                  Open campaigns
                </Link>
              }
            />
          );
        return (
          <ul>
            {measured.map((s) => (
              <Row key={s.key} s={s} currency={data.currency} busy={busy} onTry={onTry} />
            ))}
          </ul>
        );
      }}
    </Loaded>
  );
}
