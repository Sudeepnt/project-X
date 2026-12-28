/** The quarter on paper, for a board or investors. Nothing is emailed without a yes. */

import { Copy, Download, FileText, Mail, Plus, RefreshCw, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { type Column, DataTable, FormSheet, Loaded, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState, Field, Input, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Back, decisionPath, Go, herePath, hubPath, NotHere, Notice, Pill, touched, useGo, WaitingNote } from "./parts";
import type { Pack } from "./types";
import { lastQuarters, packWord, quarterName, quarterNow } from "./words";

const PACKS = "/strategy/board-packs";
type Board = { emails: string[] };

const looksLikeAddress = (s: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s);

function WhoGetsIt({ bid }: { bid: string }) {
  const board = useApi<Board>(bpath(bid, "/strategy/board"));
  const [text, setText] = useState("");
  const save = useAction((emails: string[]) => api.put<Board>(bpath(bid, "/strategy/board"), { emails }), {
    invalidate: [bpath(bid, "/strategy/board")],
    success: "Saved",
    onSuccess: () => setText(""),
  });
  const typed = text.trim();
  return (
    <Section title="Who gets it" subtitle="Nothing is emailed until you say yes to the card, every time.">
      <Loaded query={board} rows={1}>
        {({ emails }) => (
          <>
            {emails.length ? (
              <ul className="mb-4 flex flex-wrap gap-2">
                {emails.map((e) => (
                  <li
                    key={e}
                    className="inline-flex max-w-full items-center gap-1.5 rounded-full bg-muted py-1 ps-3 pe-1.5 text-sm"
                  >
                    <span className="truncate">{e}</span>
                    <button
                      type="button"
                      aria-label={`Remove ${e}`}
                      disabled={save.isPending}
                      className="rounded-full p-1 text-muted-foreground hover:bg-accent"
                      onClick={() => save.mutate(emails.filter((x) => x !== e))}
                    >
                      <X className="size-3.5" aria-hidden />
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mb-4 text-sm text-foreground/80">
                Nobody yet. Without an address a report can be copied or downloaded, but not emailed.
              </p>
            )}
            <form
              className="flex max-w-lg flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (looksLikeAddress(typed)) save.mutate([...emails, typed]);
              }}
            >
              <Field label="Add an email address" className="min-w-0 flex-1">
                {(id) => (
                  <Input
                    id={id}
                    type="email"
                    autoComplete="off"
                    placeholder="name@company.com"
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                  />
                )}
              </Field>
              <Button type="submit" className="h-10" disabled={!looksLikeAddress(typed)} loading={save.isPending}>
                Add
              </Button>
            </form>
          </>
        )}
      </Loaded>
    </Section>
  );
}

function BuildForm({ bid, have, onClose }: { bid: string; have: string[]; onClose: () => void }) {
  const go = useGo();
  const board = useApi<Board>(bpath(bid, "/strategy/board")).data?.emails;
  const free = lastQuarters(5).filter((q) => !have.includes(q));
  const now = quarterNow();
  const [period, setPeriod] = useState(free.find((q) => q !== now) ?? free[0] ?? "");
  const build = useAction(() => api.post<Pack>(bpath(bid, PACKS), { period }), {
    invalidate: [...touched(bid), bpath(bid, "/decisions"), bpath(bid, "/cockpit")],
    success: (p) => (p.waiting ? "The report is ready. Sending it waits for your yes." : "The report is ready"),
    onSuccess: (p) => go(herePath(bid, p.id)),
  });
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Put a report together"
      subtitle="The numbers, targets, risks, sales and open decisions, on one page. It takes a few seconds."
      submit="Put it together"
      pending={build.isPending}
      disabled={!period}
      onSubmit={() => build.mutate()}
    >
      {free.length ? null : (
        <Notice>Each quarter of the last year has its report already. Open one to bring it up to date.</Notice>
      )}
      <Field label="Which three months?" hint="There is one report for each quarter of the year.">
        {(id) => (
          <Select id={id} value={period} onChange={(e) => setPeriod(e.target.value)}>
            {free.map((q) => (
              <option key={q} value={q}>
                {q === now ? `${quarterName(q)} (still running)` : quarterName(q)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {board && !board.length ? (
        <Notice tone="warning">
          Nobody is on the list yet. You can read, copy and download the report, and email it later once you add an
          address.
        </Notice>
      ) : null}
      {board?.length ? (
        <Notice>
          {board.length === 1
            ? "A card to email it to one person will wait for your yes."
            : `A card to email it to ${board.length} people will wait for your yes.`}
        </Notice>
      ) : null}
    </FormSheet>
  );
}

export function BoardTab({ bid }: { bid: string }) {
  const go = useGo();
  const packs = useApi<{ items: Pack[] }>(bpath(bid, PACKS));
  const [building, setBuilding] = useState(false);
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setBuilding(true)}>
      Put a report together
    </Button>
  );
  const columns: Column<Pack>[] = [
    { header: "Three months", cell: (p) => quarterName(p.period) },
    { header: "Status", cell: (p) => <Pill word={packWord(p)} /> },
    {
      header: "Put together",
      wide: true,
      cell: (p) => (p.created_at ? formatDate(p.created_at, { day: "numeric", month: "short", year: "numeric" }) : "—"),
    },
    {
      header: "Sent",
      cell: (p) => (p.sent_at ? formatDate(p.sent_at, { day: "numeric", month: "short", year: "numeric" }) : "—"),
    },
  ];
  return (
    <>
      <WhoGetsIt bid={bid} />
      <Section
        title="Reports"
        subtitle="One is put together by itself in the first weeks after each quarter ends."
        action={packs.data?.items.length ? add : undefined}
        flush
      >
        <Loaded query={packs} rows={2}>
          {({ items }) => (
            <DataTable
              label="Reports for your board"
              rows={items}
              columns={columns}
              rowKey={(p) => p.id}
              under={(p) =>
                p.status === "draft" && p.waiting && p.decision_id ? <CardHere bid={bid} id={p.decision_id} /> : null
              }
              onRowClick={(p) => go(herePath(bid, p.id))}
              empty={
                <EmptyState
                  icon={<FileText className="size-5" aria-hidden />}
                  title="No report yet"
                  body="For people who own a share or lent you money: how the last three months went, on one page."
                  action={add}
                />
              }
            />
          )}
        </Loaded>
      </Section>
      {building ? (
        <BuildForm bid={bid} have={packs.data?.items.map((p) => p.period) ?? []} onClose={() => setBuilding(false)} />
      ) : null}
    </>
  );
}

/* ------------------------------------------------------------------ one report */

/** The headings a report keeps, in this screen's words; one it doesn't know is shown as it is. */
const HEADINGS: Record<string, string> = {
  Objectives: "What we aim for",
  "Top risks": "What could go wrong",
  "Forecast against actual": "Did the cash forecast hold?",
  "Decisions waiting": "Waiting for a decision",
};

function Words({ text }: { text: string }) {
  const lines = text.split("\n").filter((l) => l.trim());
  const points = lines.filter((l) => l.startsWith("- "));
  return (
    <div className="space-y-1.5 text-sm">
      {lines
        .filter((l) => !l.startsWith("- "))
        .map((l) => (
          <p key={l} className="text-foreground/80 break-words">
            {l}
          </p>
        ))}
      {points.length ? (
        <ul className="list-disc space-y-1 ps-5">
          {points.map((l) => (
            <li key={l} className="break-words">
              {l.slice(2)}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

const asText = (p: Pack) =>
  [quarterName(p.period), "", ...p.sections.flatMap((s) => [HEADINGS[s.title] ?? s.title, s.text, ""])]
    .join("\n")
    .trim();

export function PackPage({ bid, id }: { bid: string; id: string }) {
  const packs = useApi<{ items: Pack[] }>(bpath(bid, PACKS), { refetchInterval: 20_000 });
  const board = useApi<Board>(bpath(bid, "/strategy/board")).data?.emails ?? [];
  const p = packs.data?.items.find((x) => x.id === id);
  const at = p ? bpath(bid, `${PACKS}/${p.period}`) : "";
  const cards = [...touched(bid), bpath(bid, "/decisions"), bpath(bid, "/cockpit")];
  const send = useAction(() => api.post<Pack>(`${at}/send`), {
    invalidate: cards,
    success: "A card is waiting for your yes",
  });
  const again = useAction(() => api.post<Pack>(`${at}/refresh`), {
    invalidate: touched(bid),
    success: "Up to date with today's records",
  });
  if (packs.data && !p) return <NotHere bid={bid} />;
  return (
    <Loaded query={packs} rows={4}>
      {() =>
        p ? (
          <div>
            <Back bid={bid} tab="board">
              For your board
            </Back>
            <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
              <div className="min-w-0">
                <h1 className="text-[28px] font-semibold leading-tight tracking-[-0.03em]">{quarterName(p.period)}</h1>
                <p className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                  <Pill word={packWord(p)} />
                  {p.sent_at ? `Emailed on ${formatDate(p.sent_at)}` : null}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  icon={<Copy className="size-4" aria-hidden />}
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(asText(p));
                      toast.success("Copied");
                    } catch {
                      toast.error("Your browser didn't allow copying. Use Download instead.");
                    }
                  }}
                >
                  Copy the text
                </Button>
                <a
                  href={`${at}/text`}
                  download={`${p.period}.txt`}
                  className="inline-flex h-9 items-center gap-2 rounded-lg bg-accent px-4 text-sm font-medium hover:brightness-95"
                >
                  <Download className="size-4" aria-hidden />
                  Download
                </a>
                {p.status !== "sent" && !p.waiting ? (
                  <>
                    <Button
                      icon={<RefreshCw className="size-4" aria-hidden />}
                      loading={again.isPending}
                      onClick={() => again.mutate()}
                    >
                      Bring it up to date
                    </Button>
                    {board.length ? (
                      <Button
                        variant="primary"
                        icon={<Mail className="size-4" aria-hidden />}
                        loading={send.isPending}
                        onClick={() => send.mutate()}
                      >
                        Ask to email it
                      </Button>
                    ) : null}
                  </>
                ) : null}
              </div>
            </div>
            {p.waiting && p.decision_id ? (
              <WaitingNote bid={bid} id={p.decision_id}>
                It has not been emailed to anyone.
              </WaitingNote>
            ) : null}
            {p.status !== "sent" && !p.waiting ? (
              board.length ? (
                <Notice>
                  It has not been emailed. {board.length === 1 ? "One person is" : `${board.length} people are`} on the
                  list. {p.decision_id ? <Go to={decisionPath(bid, p.decision_id)}>See your last answer</Go> : null}
                </Notice>
              ) : (
                <Notice>
                  It can't be emailed until you <Go to={hubPath(bid, "board")}>say who gets it</Go>. You can copy or
                  download it.
                </Notice>
              )
            ) : null}
            <div className="gap-x-5 lg:columns-2 [&>*]:break-inside-avoid">
              {p.sections.map((s) => (
                <Section key={s.title} title={HEADINGS[s.title] ?? s.title}>
                  <Words text={s.text} />
                </Section>
              ))}
            </div>
          </div>
        ) : null
      }
    </Loaded>
  );
}
