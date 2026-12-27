/** What was understood of a file (before it is brought in) and what became of it (after). */
import { useState } from "react";
import { Facts } from "@/components/kit";
import { Button, Switch } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatDay, formatMoney, formatNumber } from "@/lib/format";
import { bpath, useAction } from "@/lib/queries";
import { columnLabel, WANTS } from "./columns";
import { GoPath, Notice, Pill } from "./parts";
import type { Import } from "./types";
import { importWord } from "./words";

const IMPORTS = "/onboarding/import";
export const importPaths = (bid: string) => [
  bpath(bid, IMPORTS),
  bpath(bid, "/cockpit"),
  bpath(bid, "/contacts"),
  bpath(bid, "/gtm/crm"),
  bpath(bid, "/finance"),
];

function Problems({ i }: { i: Import }) {
  if (!i.problems.length) return null;
  const more = i.problem_count - i.problems.length;
  return (
    <div>
      <h3 className="mb-2 text-[13px] font-semibold text-foreground/80">Lines that are left out</h3>
      <ul className="max-h-64 divide-y divide-border overflow-y-auto rounded-xl text-sm ring-1 ring-border">
        {i.problems.map((p) => (
          <li key={`${p.row}-${p.reason}`} className="flex gap-3 px-4 py-2.5">
            <span className="shrink-0 text-muted-foreground">Line {p.row}</span>
            <span className="min-w-0 break-words">{p.reason}</span>
          </li>
        ))}
      </ul>
      {more > 0 ? <p className="mt-2 text-[13px] text-muted-foreground">And {formatNumber(more)} more.</p> : null}
    </div>
  );
}

function Understood({ i }: { i: Import }) {
  const s = i.summary;
  const currency = s.currencies?.length === 1 ? s.currencies[0] : undefined;
  // The server also fills its other names for the same thing (a supplier is a name): only what fits this kind is said.
  const columns = Object.keys(s.columns_used ?? {}).filter((k) => WANTS[i.kind]?.some((w) => w.key === k) ?? true);
  const money = (v: number | undefined) =>
    v === undefined ? null : currency ? formatMoney(v, currency) : "In several currencies";
  return (
    <>
      <Facts
        rows={[
          ["Lines in the file", formatNumber(i.rows)],
          ["Lines that can be brought in", formatNumber(i.valid_rows)],
          ["From", s.from ? formatDay(s.from) : null],
          ["To", s.to ? formatDay(s.to) : null],
          ["Paid, together", money(s.paid_minor)],
          ["Not paid yet, together", money(s.open_minor)],
          ["Without an email", s.without_email ? formatNumber(s.without_email) : null],
        ]}
      />
      {columns.length ? (
        <p className="text-sm text-foreground/80">
          Columns used: {columns.map((k) => columnLabel(i.kind, k)).join(", ")}.
        </p>
      ) : null}
    </>
  );
}

export function Checked({
  bid,
  i,
  owner,
  onGone,
  onFix,
  onChase,
  onCommitted,
}: {
  bid: string;
  i: Import;
  owner: boolean;
  onGone: () => void;
  /** Go back to the columns; only while the file is still at hand. */
  onFix?: () => void;
  /** Whether customers are reminded of open invoices is part of the check, so changing it checks again. */
  onChase?: (on: boolean) => void;
  onCommitted?: () => void;
}) {
  const again = { invalidate: importPaths(bid) };
  const go = useAction(() => api.post<Import>(bpath(bid, `${IMPORTS}/${i.id}/commit`)), {
    ...again,
    success: "Being brought in. You can leave this page.",
    onSuccess: () => onCommitted?.(),
  });
  const drop = useAction(() => api.delete(bpath(bid, `${IMPORTS}/${i.id}`)), {
    ...again,
    success: "Thrown away. Nothing was kept.",
    onSuccess: onGone,
  });
  const [chase, setChase] = useState(!!i.options.chase_open);
  const open = i.summary.open_rows ?? 0;
  return (
    <div className="space-y-5">
      <Notice tone={i.valid_rows ? "neutral" : "critical"} className="mb-0">
        {i.valid_rows
          ? "Nothing has been kept yet. Look whether this is right."
          : "None of the lines can be brought in. The reasons are below."}
      </Notice>
      <Understood i={i} />
      <Problems i={i} />
      {i.kind === "invoices" && open ? (
        <div className="flex items-start justify-between gap-4">
          <span className="text-sm">
            Remind customers about {open === 1 ? "the 1 invoice" : `the ${formatNumber(open)} invoices`} not paid yet
            <span className="block text-[13px] text-muted-foreground">
              {chase
                ? "On. They get the usual payment reminders by email once this is brought in."
                : "Off. Nobody is reminded about these old invoices."}
              {onChase ? "" : " To change this, choose the file again."}
            </span>
          </span>
          <Switch
            label="Remind customers about invoices not paid yet"
            checked={chase}
            disabled={!onChase}
            onCheckedChange={(on) => {
              setChase(on);
              onChase?.(on);
            }}
          />
        </div>
      ) : null}
      {owner ? (
        <div className="flex flex-wrap gap-2">
          <Button
            variant="primary"
            disabled={!i.valid_rows}
            loading={go.isPending}
            onClick={async () => {
              const sure = await ask({
                title: i.valid_rows === 1 ? "Bring in 1 line?" : `Bring in ${formatNumber(i.valid_rows)} lines?`,
                body:
                  i.kind === "contacts"
                    ? "They are added to your people. Someone who is already there isn't added twice."
                    : "They are written into your books on their own old dates. That can't be undone in one go, so be sure the totals are right.",
                confirmLabel: "Bring them in",
              });
              if (sure) go.mutate();
            }}
          >
            Bring them in
          </Button>
          {onFix ? <Button onClick={onFix}>Fix the columns</Button> : null}
          <Button variant="ghost" loading={drop.isPending} onClick={() => drop.mutate()}>
            Throw this away
          </Button>
        </div>
      ) : null}
    </div>
  );
}

const WHERE: Record<string, [string, string, string]> = {
  contacts: ["audience", "people", "See your people"],
  invoices: ["money", "invoices", "See your invoices"],
  bills: ["books", "bills", "See your bills"],
};

export function Result({ bid, i }: { bid: string; i: Import }) {
  const w = WHERE[i.kind];
  const running = i.status === "running";
  const done = i.valid_rows ? Math.min(100, Math.round((i.done_rows / i.valid_rows) * 100)) : 0;
  return (
    <div className="space-y-5">
      <Pill word={importWord(i)} />
      {running ? (
        <div>
          <div
            className="h-2 overflow-hidden rounded-full bg-accent"
            role="progressbar"
            aria-label="How far it is"
            aria-valuenow={done}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div className="h-full bg-brand" style={{ width: `${done}%` }} />
          </div>
          <p className="mt-2 text-sm text-foreground/80">
            {formatNumber(i.done_rows)} of {formatNumber(i.valid_rows)} lines
          </p>
        </div>
      ) : (
        <Facts
          rows={[
            ["Added", formatNumber(i.created)],
            ["Already there, so left alone", formatNumber(i.already_there)],
            ["Left out", formatNumber(i.problem_count)],
          ]}
        />
      )}
      <Understood i={i} />
      <Problems i={i} />
      {w && !running ? <GoPath path={areaPath(bid, w[0], w[1])}>{w[2]}</GoPath> : null}
    </div>
  );
}
