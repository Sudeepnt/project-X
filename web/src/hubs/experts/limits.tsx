/** What the AI may agree to: the limits, the signed permission that proves them, and each payment you approved. */
import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { DataTable, Facts, FormSheet, Loaded, LoadedList, Section } from "@/components/kit";
import { Button, EmptyState, Field, Select, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { areaPath } from "@/hubs/registry";
import { api, errorMessage } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/format";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { decisionPath, Go, Pill } from "./parts";
import type { Claims, Limits, Permission } from "./types";
import { actionWord, type Word } from "./words";

const fullDate = (iso: string | null | undefined) =>
  formatDate(iso, { day: "numeric", month: "short", year: "numeric" });

/** The limits in words, for a general permission; what was approved, for a single payment. */
function claimRows(c: Claims): [string, string | null][] {
  const money = (n: number | null | undefined) => (n == null || !c.currency ? null : formatMoney(n, c.currency));
  if (c.kind === "cart") {
    return [
      ["For", actionWord(c.action)],
      ["Paid to", c.payee ?? null],
      ["Amount", money(c.amount_minor)],
      ["Approved by a person", c.approved_at ? fullDate(c.approved_at) : null],
    ];
  }
  return [
    ["May talk about", c.may_discuss?.length ? c.may_discuss.join(", ") : "Everything on the business's card"],
    ["Never sells below", money(c.sell_floor_minor) ?? "No limit set"],
    ["Never pays above", money(c.buy_ceiling_minor) ?? "No limit set"],
    ["Longest job", c.max_days == null ? "No limit set" : c.max_days === 1 ? "1 day" : `${c.max_days} days`],
  ];
}

function word(p: Permission): Word {
  if (p.revoked) return ["Withdrawn", "neutral"];
  return new Date(p.expires_at).getTime() < Date.now() ? ["Ended", "neutral"] : ["In force", "good"];
}

/** Signed limits are a copy: when the limits change, the signed copy is out of date. */
const outOfDate = (c: Claims, l: Limits) =>
  (c.sell_floor_minor ?? null) !== l.sell_floor_minor ||
  (c.buy_ceiling_minor ?? null) !== l.buy_ceiling_minor ||
  (c.max_days ?? null) !== l.max_days ||
  c.currency !== l.currency ||
  [...(c.may_discuss ?? [])].sort().join("\n") !== [...l.topics].sort().join("\n");

export function LimitsTab({ bid }: { bid: string }) {
  const [signing, setSigning] = useState(false);
  const limits = useApi<Limits>(bpath(bid, "/network/village/mandate"));
  const path = bpath(bid, "/network/mandates");
  const general = useList<Permission>(`${path}?kind=intent&limit=20`);
  const live = general.rows?.find((p) => word(p)[0] === "In force");
  const withdraw = useAction((id: string) => api.post(`${path}/${id}/revoke`), {
    invalidate: [path],
    success: "Withdrawn. Nobody can rely on it any more.",
  });
  const askWithdraw = async (p: Permission, body: string) => {
    const sure = await ask({
      title: "Withdraw this permission?",
      body,
      confirmLabel: "Withdraw it",
      destructive: true,
    });
    if (sure) withdraw.mutate(p.id);
  };
  const old = general.rows?.filter((p) => p !== live) ?? [];
  return (
    <>
      <Section
        title="Its limits"
        subtitle="When your AI talks to other businesses it stays inside these. A deal still needs your own signature."
        action={<Go to={areaPath(bid, "village", "house")}>Change them</Go>}
      >
        <Loaded query={limits} rows={2}>
          {(l) => (
            <Facts
              rows={[
                ...claimRows({
                  may_discuss: l.topics,
                  currency: l.currency,
                  sell_floor_minor: l.sell_floor_minor,
                  buy_ceiling_minor: l.buy_ceiling_minor,
                  max_days: l.max_days,
                }),
                ["Words it never shares", l.never_share.length ? l.never_share.join(", ") : "None listed"],
              ]}
            />
          )}
        </Loaded>
      </Section>
      <Section
        title="Your signed permission"
        subtitle="Proof other businesses can check, so they know what your AI may and may not agree to."
        action={
          live ? (
            <Button onClick={() => setSigning(true)}>Sign a new one</Button>
          ) : (
            <Button variant="primary" onClick={() => setSigning(true)}>
              Sign one
            </Button>
          )
        }
      >
        <LoadedList list={general} rows={2}>
          {() =>
            live ? (
              <div className="space-y-4">
                {limits.data && outOfDate(live.claims, limits.data) ? (
                  <p className="rounded-xl bg-warning/12 px-3.5 py-2.5 text-sm">
                    Your limits have changed since you signed this. Sign a new one so others see the right limits.
                  </p>
                ) : null}
                <Facts
                  rows={[
                    ...claimRows(live.claims),
                    ["Signed", fullDate(live.created_at)],
                    ["In force until", fullDate(live.expires_at)],
                  ]}
                />
                <div className="flex flex-wrap gap-2">
                  <CopyButton text={live.token} />
                  <Button
                    variant="ghost"
                    disabled={withdraw.isPending}
                    onClick={() =>
                      askWithdraw(live, "From now on, a business that checks it is told it was withdrawn.")
                    }
                  >
                    Withdraw it
                  </Button>
                </div>
              </div>
            ) : (
              <p className="text-sm text-foreground/80">
                You have none in force. Your AI can still talk to others, but it can't prove what it may agree to.
              </p>
            )
          }
        </LoadedList>
        {old.length ? (
          <details className="mt-4 text-sm">
            <summary className="cursor-pointer font-medium text-foreground/80">Earlier ones</summary>
            <ul className="mt-2 divide-y divide-border">
              {old.map((p) => (
                <li key={p.id} className="flex items-center justify-between gap-3 py-2">
                  <span>Signed {fullDate(p.created_at)}</span>
                  <Pill word={word(p)} />
                </li>
              ))}
            </ul>
            {general.hasMore ? (
              <Button size="sm" variant="ghost" loading={general.loadingMore} onClick={general.more}>
                Show more
              </Button>
            ) : null}
          </details>
        ) : null}
      </Section>
      <CheckOne />
      <Payments bid={bid} withdraw={askWithdraw} busy={withdraw.isPending} />
      {signing ? (
        <SignSheet path={path} limits={limits.data} replaces={!!live} onClose={() => setSigning(false)} />
      ) : null}
    </>
  );
}

function CopyButton({ text }: { text: string }) {
  return (
    <Button
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          toast.success(`Copied. Whoever gets it can check it is real at ${window.location.origin}/check-permission`);
        } catch {
          toast.error("Your browser didn't let us copy it.");
        }
      }}
    >
      Copy it to show someone
    </Button>
  );
}

function SignSheet({
  path,
  limits,
  replaces,
  onClose,
}: {
  path: string;
  limits: Limits | undefined;
  replaces: boolean;
  onClose: () => void;
}) {
  const [days, setDays] = useState(30);
  const sign = useAction(() => api.post(`${path}/intent`, { days }), {
    invalidate: [path],
    success: "Signed. Your AI shows it from now on.",
    onSuccess: onClose,
  });
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Sign what your AI may agree to"
      subtitle={
        replaces ? "This takes the place of the one in force now." : "It goes along with every message your AI sends."
      }
      submit="Sign it"
      pending={sign.isPending}
      disabled={!limits}
      onSubmit={() => sign.mutate()}
    >
      {limits ? (
        <Facts
          rows={claimRows({
            may_discuss: limits.topics,
            currency: limits.currency,
            sell_floor_minor: limits.sell_floor_minor,
            buy_ceiling_minor: limits.buy_ceiling_minor,
            max_days: limits.max_days,
          })}
        />
      ) : null}
      <Field label="For how long?" hint="You can withdraw it any day before that.">
        {(id) => (
          <Select id={id} value={days} onChange={(e) => setDays(Number(e.target.value))}>
            <option value={7}>A week</option>
            <option value={30}>30 days</option>
            <option value={90}>90 days</option>
            <option value={365}>A year</option>
          </Select>
        )}
      </Field>
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ one payment at a time */

function Payments({
  bid,
  withdraw,
  busy,
}: {
  bid: string;
  withdraw: (p: Permission, body: string) => void;
  busy: boolean;
}) {
  const list = useList<Permission>(`${bpath(bid, "/network/mandates")}?kind=cart&limit=10`);
  return (
    <Section
      title="Payments you said yes to"
      subtitle="Each yes to a payment is signed for that amount only, and can be checked for 7 days."
      flush
    >
      <LoadedList list={list} rows={2}>
        {(rows) => (
          <DataTable
            label="Payments you approved"
            rows={rows}
            rowKey={(p) => p.id}
            hasMore={list.hasMore}
            onMore={list.more}
            loadingMore={list.loadingMore}
            empty={
              <EmptyState
                icon={<ShieldCheck className="size-6" />}
                title="No payments yet"
                body="When you approve a payment, the signed proof of your yes is kept here."
              />
            }
            columns={[
              {
                header: "For",
                cell: (p) => (
                  <span className="block max-w-sm">
                    <span className="block font-medium">{actionWord(p.claims.action)}</span>
                    {p.claims.payee ? (
                      <span className="block text-[13px] text-muted-foreground">To {p.claims.payee}</span>
                    ) : null}
                  </span>
                ),
              },
              {
                header: "Amount",
                align: "right",
                className: "whitespace-nowrap",
                cell: (p) =>
                  p.claims.amount_minor != null && p.claims.currency
                    ? formatMoney(p.claims.amount_minor, p.claims.currency)
                    : "—",
              },
              { header: "Signed", className: "whitespace-nowrap", cell: (p) => fullDate(p.created_at) },
              { header: "Status", cell: (p) => <Pill word={word(p)} /> },
              {
                header: "",
                align: "right",
                className: "whitespace-nowrap",
                cell: (p) => (
                  <span className="inline-flex items-center gap-3">
                    {p.decision_id ? <Go to={decisionPath(bid, p.decision_id)}>The decision</Go> : null}
                    {word(p)[0] === "In force" ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() =>
                          withdraw(
                            p,
                            "The proof stops being valid. It does not bring back money that has already been paid.",
                          )
                        }
                      >
                        Withdraw
                      </Button>
                    ) : null}
                  </span>
                ),
              },
            ]}
          />
        )}
      </LoadedList>
    </Section>
  );
}

/* ------------------------------------------------------------------ a permission somebody else shows */

function CheckOne() {
  const [token, setToken] = useState("");
  const [bad, setBad] = useState<string | null>(null);
  const [good, setGood] = useState<Claims | null>(null);
  const check = useAction(async () => {
    setBad(null);
    setGood(null);
    try {
      const r = await api.post<{ claims: Claims }>("/api/v1/public/mandates/verify", { token: token.trim() });
      setGood(r.claims);
    } catch (e) {
      // Not an error of ours: this is the answer to the question.
      setBad(errorMessage(e));
    }
  });
  return (
    <Section title="Check one you were given" subtitle="Paste a signed permission another business's AI showed you.">
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (token.trim().length >= 10) check.mutate();
        }}
      >
        <Field label="The signed permission">
          {(id) => (
            <Textarea
              id={id}
              className="min-h-20 font-mono text-[13px] break-all"
              maxLength={4000}
              value={token}
              onChange={(e) => setToken(e.target.value)}
            />
          )}
        </Field>
        <Button type="submit" loading={check.isPending} disabled={token.trim().length < 10}>
          Check it
        </Button>
      </form>
      <div role="status" className="mt-4 empty:hidden">
        {bad ? (
          <p className="rounded-xl bg-destructive/10 px-3.5 py-2.5 text-sm">
            <span className="font-medium">Don't rely on it.</span> {bad}.
          </p>
        ) : null}
        {good ? (
          <div>
            <p className="rounded-xl bg-success/10 px-3.5 py-2.5 text-sm">
              <span className="font-medium">It is real and in force.</span> This is all their AI may agree to:
            </p>
            <Facts
              rows={[
                ...claimRows(good),
                ["In force until", good.exp ? fullDate(new Date(good.exp * 1000).toISOString()) : null],
              ]}
            />
          </div>
        ) : null}
      </div>
    </Section>
  );
}
