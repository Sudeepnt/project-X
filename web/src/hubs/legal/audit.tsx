/** Records for an auditor: one download with the period's journal, invoices, bills, bank lines, filings and approvals. */
import { Download, FolderArchive } from "lucide-react";
import { useState } from "react";
import { Section } from "@/components/kit";
import { Button, EmptyState, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { ListLoaded, legalPaths } from "./parts";
import type { AuditPack } from "./types";
import { day, packPart, today } from "./words";

const lastYear = () => String(new Date().getFullYear() - 1);

function Pack({ bid, p }: { bid: string; p: AuditPack }) {
  const parts = Object.entries(p.contents);
  // A download link runs out, so a new one is asked for at the moment of the click.
  const fetch = useAction(() => api.get<AuditPack>(bpath(bid, `/compliance/audit-bundles/${p.id}`)), {
    onSuccess: (fresh) => window.location.assign(fresh.download),
  });
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <p className="text-sm font-semibold">
            {p.period_start && p.period_end ? `${day(p.period_start)} to ${day(p.period_end)}` : "Records pack"}
          </p>
          {p.created_at ? (
            <p className="text-[13px] text-muted-foreground">Built {formatDateTime(p.created_at)}</p>
          ) : null}
        </div>
        <Button
          icon={<Download className="size-4" aria-hidden />}
          loading={fetch.isPending}
          onClick={() => fetch.mutate()}
        >
          Download
        </Button>
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-1 text-[13px] sm:grid-cols-3">
        {parts.map(([k, n]) => (
          <div key={k} className="flex justify-between gap-3">
            <dt className="text-muted-foreground">{packPart(k)}</dt>
            <dd className="tabular">{formatNumber(n)}</dd>
          </div>
        ))}
      </dl>
    </li>
  );
}

export function AuditTab({ bid }: { bid: string }) {
  const [start, setStart] = useState(`${lastYear()}-01-01`);
  const [end, setEnd] = useState(`${lastYear()}-12-31`);
  const list = useList<AuditPack>(bpath(bid, "/compliance/audit-bundles?limit=20"));
  const backwards = !!start && !!end && end < start;
  const build = useAction(() => api.post<AuditPack>(bpath(bid, "/compliance/audit-bundles"), { start, end }), {
    invalidate: legalPaths(bid),
    success: "The pack is ready to download",
  });
  return (
    <>
      <Section
        title="Build a pack"
        subtitle="Pick a period and the journal, invoices, bills, bank lines, tax filings and approvals are gathered into one download, as spreadsheets an auditor can open."
      >
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (start && end && !backwards) build.mutate();
          }}
        >
          <Field label="From" className="w-full sm:w-44">
            {(id) => (
              <Input
                id={id}
                type="date"
                required
                max={today()}
                value={start}
                onChange={(e) => setStart(e.target.value)}
              />
            )}
          </Field>
          <Field label="To" className="w-full sm:w-44" error={backwards ? "Before the start." : null}>
            {(id) => <Input id={id} type="date" required value={end} onChange={(e) => setEnd(e.target.value)} />}
          </Field>
          <Button
            type="submit"
            variant="primary"
            className={backwards ? "mb-[26px]" : undefined}
            loading={build.isPending}
            disabled={!start || !end || backwards}
          >
            Build the pack
          </Button>
        </form>
      </Section>
      <Section
        title="Packs built so far"
        subtitle="Each download link is fresh every time this page opens. Last year's pack is also built by itself once that year's books are closed."
        flush
      >
        <ListLoaded list={list}>
          {(rows) =>
            rows.length ? (
              <>
                <ul className="divide-y divide-border border-t border-border">
                  {rows.map((p) => (
                    <Pack key={p.id} bid={bid} p={p} />
                  ))}
                </ul>
                {list.hasMore ? (
                  <div className="border-t border-border px-5 py-3 text-center">
                    <Button variant="ghost" size="sm" loading={list.loadingMore} onClick={() => list.more()}>
                      Show more
                    </Button>
                  </div>
                ) : null}
              </>
            ) : (
              <EmptyState
                icon={<FolderArchive className="size-5" aria-hidden />}
                title="No packs yet"
                body="Pick a period above and build the first one. It takes a moment."
              />
            )
          }
        </ListLoaded>
      </Section>
    </>
  );
}
