/**
 * The accountant's app: copying invoices and payments into the accounting program the business already uses.
 * This card only shows and steers what the server already does (start, choices, problems, try again, stop).
 */
import { useState } from "react";
import { Facts, Loaded, Section } from "@/components/kit";
import { Badge, Button, Field, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatNumber, sentence, timeAgo } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Note, TextLink } from "./shared";
import type { AccountingApp, AppOption, ToolApp } from "./types";
import { day } from "./words";

type Setup = {
  connection_id: string;
  company?: string;
  sales?: string;
  deposit?: string;
  taxes?: Record<string, string>;
  active?: boolean;
};

const optionId = (o: string | AppOption) => (typeof o === "string" ? o : o.id);
const optionName = (o: string | AppOption) => (typeof o === "string" ? o : o.name);

function copiedWords(kind: string, n: number): string {
  const count = formatNumber(n);
  if (kind === "customer") return n === 1 ? "1 customer" : `${count} customers`;
  if (kind === "invoice") return n === 1 ? "1 invoice" : `${count} invoices`;
  if (kind === "payment") return n === 1 ? "1 payment" : `${count} payments`;
  return `${sentence(kind)}: ${count}`;
}

/** What the app still needs to be told (which company, where sales go, which tax is which), from the server's own lists. */
function Choices({
  answer,
  pending,
  onSave,
}: {
  answer: AccountingApp;
  pending: boolean;
  onSave: (picks: Partial<Setup>) => void;
}) {
  const [company, setCompany] = useState("");
  const [sales, setSales] = useState(answer.chosen?.sales ?? "");
  const [deposit, setDeposit] = useState(answer.chosen?.deposit ?? "");
  const [taxes, setTaxes] = useState<Record<string, string>>(answer.chosen?.taxes ?? {});
  const o = answer.options ?? {};
  const companies = (o.companies ?? []).map((c) => ({ id: optionId(c), name: optionName(c) }));
  const pick = (label: string, hint: string, value: string, change: (v: string) => void, options: AppOption[]) =>
    options.length ? (
      <Field key={label} label={label} hint={hint}>
        {(id) => (
          <Select id={id} value={value} onChange={(e) => change(e.target.value)}>
            <option value="">Choose</option>
            {options.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
              </option>
            ))}
          </Select>
        )}
      </Field>
    ) : null;
  return (
    <div className="space-y-4">
      {answer.missing?.length ? (
        <Note tone="warning">Copying starts once these are chosen: {answer.missing.join(", ")}.</Note>
      ) : null}
      <div className="grid gap-4 md:grid-cols-2">
        {companies.length > 1
          ? pick("Which company", "Your sign-in covers more than one.", company, setCompany, companies)
          : null}
        {pick("Where your sales go", "The income account in the program.", sales, setSales, o.sales ?? [])}
        {pick(
          "Where payments arrive",
          "The bank or cash account in the program.",
          deposit,
          setDeposit,
          o.deposit ?? [],
        )}
        {Object.keys(taxes).map((rate) =>
          pick(
            `The program's tax for your ${Number(rate.split(":")[0]) / 100}% rate`,
            "So the tax on a copied invoice is the right one.",
            taxes[rate] ?? "",
            (v) => setTaxes({ ...taxes, [rate]: v }),
            o.taxes ?? [],
          ),
        )}
      </div>
      <Button
        variant="primary"
        loading={pending}
        onClick={() =>
          onSave({
            ...(company ? { company } : {}),
            ...(sales ? { sales } : {}),
            ...(deposit ? { deposit } : {}),
            taxes: Object.fromEntries(Object.entries(taxes).filter(([, v]) => v)),
          })
        }
      >
        Save these choices
      </Button>
    </div>
  );
}

export function AccountantApp({ bid }: { bid: string }) {
  const status = useApi<AccountingApp>(bpath(bid, "/finance/accounting-app"));
  const tools = useApi<{ items: ToolApp[] }>(bpath(bid, "/apps"));
  const [answer, setAnswer] = useState<AccountingApp | null>(null);
  const [connection, setConnection] = useState("");
  const again = [bpath(bid, "/finance/accounting-app")];
  const setUp = useAction((body: Setup) => api.put<AccountingApp>(bpath(bid, "/finance/accounting-app"), body), {
    invalidate: again,
    onSuccess: setAnswer,
  });
  const stop = useAction(() => api.delete(bpath(bid, "/finance/accounting-app")), {
    invalidate: again,
    success: "Copying stopped",
    onSuccess: () => setAnswer(null),
  });
  const retry = useAction((id: string) => api.post(bpath(bid, `/finance/accounting-app/problems/${id}/retry`)), {
    invalidate: again,
    success: "Trying again",
  });
  // Accounting programs sit under "finance" in Tools; the server says no to one it cannot copy into.
  const connected = (tools.data?.items ?? [])
    .filter((a) => a.category === "finance")
    .flatMap((a) =>
      a.connections
        .filter((c) => c.status === "connected")
        .map((c) => ({ id: c.id, title: a.title, account: c.account, key: a.key })),
    );

  return (
    <Section
      title="Your accountant's app"
      subtitle="If your accountant works in an accounting program, your customers, invoices and payments can be copied into it as they happen."
    >
      <Loaded query={status} rows={1}>
        {(s) => {
          const mine = connected.find((c) => c.key === s.app) ?? connected[0];
          if (!s.app)
            return connected.length ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-end gap-3">
                  <Field label="Copy into, from the programs you have connected in Tools">
                    {(id) => (
                      <Select
                        id={id}
                        value={connection || connected[0]?.id}
                        onChange={(e) => setConnection(e.target.value)}
                      >
                        {connected.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.account ? `${c.title} (${c.account})` : c.title}
                          </option>
                        ))}
                      </Select>
                    )}
                  </Field>
                  <Button
                    variant="primary"
                    loading={setUp.isPending}
                    onClick={() => setUp.mutate({ connection_id: connection || (connected[0]?.id as string) })}
                  >
                    Start copying
                  </Button>
                </div>
                {answer ? (
                  <Choices
                    answer={answer}
                    pending={setUp.isPending}
                    onSave={(p) => setUp.mutate({ connection_id: connection || (connected[0]?.id as string), ...p })}
                  />
                ) : null}
              </div>
            ) : (
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="text-sm">
                  <Badge>Not connected</Badge>{" "}
                  <span className="text-foreground/80">
                    Connect your accounting program in Tools first, with changes allowed. Then come back here to start
                    copying.
                  </span>
                </p>
                <TextLink to={`/b/${bid}/tools`}>Open Tools</TextLink>
              </div>
            );
          const shown = answer?.app === s.app ? { ...s, missing: answer.missing, options: answer.options } : s;
          return (
            <div className="space-y-5">
              <Facts
                rows={[
                  ["Program", s.title ?? sentence(s.app)],
                  ["Company in it", s.company],
                  [
                    "Copying",
                    <Badge key="a" tone={s.active ? "good" : "neutral"}>
                      {s.active ? "On" : "Stopped"}
                    </Badge>,
                  ],
                  ["Invoices copied from", s.since ? day(s.since, true) : null],
                  ["Last looked", s.last_run_at ? timeAgo(s.last_run_at) : "Not yet"],
                  [
                    "Copied so far",
                    Object.entries(s.copied ?? {})
                      .map(([k, n]) => copiedWords(k, n))
                      .join(", ") || "Nothing yet",
                  ],
                ]}
              />
              {s.last_error ? <Note tone="critical">{s.last_error}</Note> : null}
              {shown.missing?.length || shown.options ? (
                <Choices
                  answer={shown}
                  pending={setUp.isPending}
                  onSave={(p) => mine && setUp.mutate({ connection_id: mine.id, ...p })}
                />
              ) : null}
              {s.problems?.length ? (
                <div>
                  <h3 className="mb-1 text-[13px] font-medium text-foreground/80">Could not be copied</h3>
                  <ul className="divide-y divide-border">
                    {s.problems.map((p) => (
                      <li
                        key={p.id}
                        className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5 text-sm"
                      >
                        <span className="min-w-0">
                          <span className="font-medium">{p.what}</span>
                          <span className="block text-[13px] text-muted-foreground">
                            {p.why}
                            {p.in_the_app ? " It is in the program, but not the same as here." : ""}
                          </span>
                        </span>
                        <Button size="sm" disabled={retry.isPending} onClick={() => retry.mutate(p.id)}>
                          {p.in_the_app ? "I have checked it" : "Try again"}
                        </Button>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {s.by_hand?.length ? (
                <div>
                  <h3 className="mb-1 text-[13px] font-medium text-foreground/80">To enter in the program by hand</h3>
                  <ul className="list-disc space-y-1 ps-5 text-sm text-foreground/80">
                    {s.by_hand.map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              <div className="flex flex-wrap gap-2">
                {s.active ? (
                  <Button
                    variant="ghost"
                    loading={stop.isPending}
                    onClick={async () => {
                      const sure = await ask({
                        title: "Stop copying?",
                        body: "What is already in the accounting program stays there. You can start again later and it carries on from where it stopped.",
                        confirmLabel: "Stop copying",
                        destructive: true,
                      });
                      if (sure) stop.mutate();
                    }}
                  >
                    Stop copying
                  </Button>
                ) : mine ? (
                  <Button loading={setUp.isPending} onClick={() => setUp.mutate({ connection_id: mine.id })}>
                    Start copying again
                  </Button>
                ) : (
                  <Note>
                    The program is no longer connected.{" "}
                    <TextLink to={`/b/${bid}/tools`}>Connect it again in Tools</TextLink> to carry on copying.
                  </Note>
                )}
              </div>
            </div>
          );
        }}
      </Loaded>
    </Section>
  );
}
