/** The bank: accounts, statements, and saying what each bank line was. */
import { Landmark, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { DataTable, Facts, FormSheet, Loaded, Section, useParam, useTab } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Segmented, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatMoney, formatNumber, timeAgo } from "@/lib/format";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { Help, Note, TextLink, useBusiness } from "./shared";
import type { Accounts, BankAccount, BankLine, Bill, Choice, LinesFirst, Suggestion, UploadResult } from "./types";
import { day, lineStatus, matchedWords } from "./words";

const SHOW = ["unmatched", "matched", "ignored"] as const;
type MatchBody = { kind: string; ref?: string; account?: string };
interface OpenInvoice {
  id: string;
  number: string;
  currency: string;
  total_minor: number;
  paid_minor: number;
}

function Amount({ line }: { line: BankLine }) {
  return (
    <span className={cn("tabular", line.amount_minor > 0 && "text-success")}>
      {line.amount_minor > 0 ? "+" : ""}
      {formatMoney(line.amount_minor, line.currency)}
    </span>
  );
}

const suggestionWords = (s: Suggestion): string =>
  s.type === "bill"
    ? `It paid the bill from ${s.label}`
    : s.type === "invoice"
      ? `It is for invoice ${s.label}`
      : s.type === "payment"
        ? `It is the payment through ${s.label}`
        : s.label;

/** What an upload did, one whole sentence per fact. */
function uploadWords(r: UploadResult): string[] {
  if (r.lines === 0) return ["That file had no lines in it."];
  const n = formatNumber(r.lines);
  if (r.new === 0)
    return [r.lines === 1 ? "1 line read, and it was already here." : `${n} lines read, all of them already here.`];
  const read =
    r.lines === 1
      ? "1 line read, and it is new."
      : r.new === 1
        ? `${n} lines read, 1 of them new.`
        : `${n} lines read, ${formatNumber(r.new)} of them new.`;
  const matched =
    r.matched === 0
      ? "None could be matched by itself."
      : r.matched === 1
        ? "1 was matched by itself."
        : `${formatNumber(r.matched)} were matched by themselves.`;
  const left =
    r.unmatched === 0
      ? "Nothing is waiting to be sorted."
      : r.unmatched === 1
        ? "1 line is waiting for you to sort."
        : `${formatNumber(r.unmatched)} lines are waiting for you to sort.`;
  return [read, matched, left];
}

function AccountRow({ bid, account }: { bid: string; account: BankAccount }) {
  const input = useRef<HTMLInputElement>(null);
  const [result, setResult] = useState<UploadResult | null>(null);
  const upload = useAction(
    (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return api.post<UploadResult>(bpath(bid, `/finance/bank/accounts/${account.id}/statement`), form);
    },
    { invalidate: [bpath(bid, "/finance")], onSuccess: setResult },
  );
  return (
    <li className="px-5 py-3.5">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <p className="text-sm font-medium">{account.name}</p>
          <p className="text-[13px] text-muted-foreground">
            {account.currency}
            {account.last_synced_at ? `, last statement ${timeAgo(account.last_synced_at)}` : ", no statement yet"}
          </p>
        </div>
        <input
          ref={input}
          type="file"
          accept=".csv,.ofx,.qfx,text/csv"
          className="sr-only"
          aria-label={`Statement file for ${account.name}`}
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) upload.mutate(file);
            e.target.value = "";
          }}
        />
        <Button
          icon={<Upload className="size-4" aria-hidden />}
          loading={upload.isPending}
          onClick={() => input.current?.click()}
        >
          Upload statement
        </Button>
      </div>
      {result ? (
        <Note tone={result.new ? "good" : "neutral"} className="mt-3">
          {uploadWords(result).join(" ")}
        </Note>
      ) : null}
    </li>
  );
}

function AddAccount({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const { currency } = useBusiness(bid);
  const [name, setName] = useState("");
  const [cur, setCur] = useState("");
  const add = useAction(
    () =>
      api.post(bpath(bid, "/finance/bank/accounts"), { name: name.trim(), currency: (cur || currency).toUpperCase() }),
    {
      invalidate: [bpath(bid, "/finance")],
      success: "Bank account added",
      onSuccess: () => {
        setName("");
        setCur("");
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add a bank account"
      subtitle="Nothing connects to your bank. You upload the statements you download from it."
      submit="Add bank account"
      pending={add.isPending}
      disabled={name.trim().length < 2}
      onSubmit={() => add.mutate()}
    >
      <Field label="What you call it" hint="For example the bank's name and the kind of account.">
        {(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required />}
      </Field>
      <Field label="Currency" hint="The three-letter code of the money the account holds.">
        {(id) => (
          <Input
            id={id}
            value={cur || currency}
            onChange={(e) => setCur(e.target.value.toUpperCase())}
            maxLength={3}
            minLength={3}
            className="w-28 uppercase"
            required
          />
        )}
      </Field>
    </FormSheet>
  );
}

/** Everything a person can say about one bank line that is not sorted yet. */
function SortSheet({
  bid,
  line,
  choices,
  onClose,
}: {
  bid: string;
  line: BankLine | null;
  choices: LinesFirst["accounts"];
  onClose: () => void;
}) {
  const out = (line?.amount_minor ?? 0) < 0;
  const bills = useList<Bill>(line && out ? bpath(bid, "/finance/bills?status=open,approved") : null);
  const invoices = useList<OpenInvoice>(
    line && !out ? bpath(bid, "/finance/invoices?status=sent,partially_paid,overdue") : null,
  );
  const match = useAction(
    (body: MatchBody) => api.post<BankLine>(bpath(bid, `/finance/bank/transactions/${line?.id}/match`), body),
    { invalidate: [bpath(bid, "/finance")], success: "Sorted", onSuccess: onClose },
  );
  if (!line)
    return (
      <Sheet open={false} onOpenChange={onClose} title="Bank line">
        {null}
      </Sheet>
    );
  const sorted = line.status !== "unmatched";
  const suggested = new Set((line.suggestions ?? []).map((x) => x.id));
  const fitting = (bills.rows ?? []).filter(
    (b) => b.amount_minor === -line.amount_minor && b.currency === line.currency && !suggested.has(b.id),
  );
  const owing = (invoices.rows ?? []).filter((i) => i.currency === line.currency && !suggested.has(i.id));
  const others: Choice[] = (out ? choices?.out : choices?.in) ?? [];
  const setAside = async () => {
    const sure = await ask({
      title: "Set this line aside?",
      body: "Use this only for money that is not the business's. Nothing is written to the books for it, and it cannot be undone.",
      confirmLabel: "Set aside",
      destructive: true,
    });
    if (sure) match.mutate({ kind: "ignore" });
  };
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={line.description || "Bank line"}
      subtitle={day(line.posted_on, true)}
    >
      <Facts
        rows={[
          [out ? "Money out" : "Money in", <Amount key="a" line={line} />],
          ["Balance after it", line.balance_minor == null ? null : formatMoney(line.balance_minor, line.currency)],
          [
            "Where it stands",
            <Badge key="s" tone={lineStatus(line.status).tone}>
              {lineStatus(line.status).label}
            </Badge>,
          ],
        ]}
      />
      {sorted ? (
        <Note className="mt-4">
          {line.matched
            ? `This line is sorted: ${matchedWords(line.matched, Object.fromEntries([...(choices?.out ?? []), ...(choices?.in ?? [])].map((c) => [c.key, c.name])))}.`
            : "This line was set aside. Nothing was written to the books for it."}{" "}
          A sorted line cannot be changed here.
        </Note>
      ) : (
        <div className="mt-5 space-y-6">
          {line.suggestions.length ? (
            <div>
              <h3 className="mb-2 text-[13px] font-medium text-foreground/80">Looks like</h3>
              <div className="flex flex-col items-start gap-2">
                {line.suggestions.map((s) => (
                  <Button
                    key={`${s.type}-${s.id}`}
                    disabled={match.isPending}
                    onClick={() => match.mutate({ kind: s.type, ref: s.id })}
                  >
                    {suggestionWords(s)}
                  </Button>
                ))}
              </div>
            </div>
          ) : null}
          {out ? (
            <div>
              <h3 className="mb-2 text-[13px] font-medium text-foreground/80">It paid a bill</h3>
              {bills.rows === undefined ? (
                <p className="text-[13px] text-muted-foreground">Looking for bills of this amount…</p>
              ) : fitting.length ? (
                <div className="flex flex-col items-start gap-2">
                  {fitting.map((b) => (
                    <Button
                      key={b.id}
                      disabled={match.isPending}
                      onClick={() => match.mutate({ kind: "bill", ref: b.id })}
                    >
                      {b.supplier}, due {day(b.due_date)}
                    </Button>
                  ))}
                </div>
              ) : line.suggestions.some((x) => x.type === "bill") ? (
                <p className="text-[13px] text-muted-foreground">
                  The bills for exactly this amount are the ones above.
                </p>
              ) : (
                <p className="text-[13px] text-muted-foreground">
                  No bill to pay is for exactly this amount. If it was a bill,{" "}
                  <TextLink to={`/b/${bid}/books?tab=bills`}>add the bill</TextLink> first; otherwise say below what it
                  was.
                </p>
              )}
            </div>
          ) : (
            <div>
              <h3 className="mb-2 text-[13px] font-medium text-foreground/80">A customer paid an invoice</h3>
              {invoices.rows === undefined ? (
                <p className="text-[13px] text-muted-foreground">Looking for invoices waiting to be paid…</p>
              ) : owing.length ? (
                <div className="flex flex-col items-start gap-2">
                  {owing.slice(0, 12).map((i) => (
                    <Button
                      key={i.id}
                      disabled={match.isPending}
                      onClick={() => match.mutate({ kind: "invoice", ref: i.id })}
                    >
                      {i.number}, {formatMoney(i.total_minor - i.paid_minor, i.currency)} still owed
                    </Button>
                  ))}
                </div>
              ) : (
                <p className="text-[13px] text-muted-foreground">No invoice is waiting to be paid.</p>
              )}
            </div>
          )}
          {others.length ? (
            <div>
              <h3 className="mb-2 text-[13px] font-medium text-foreground/80">
                {out ? "Or it was a cost" : "Or it was"}
              </h3>
              <div className="flex flex-wrap gap-2">
                {others.map((c) => (
                  <Button
                    key={c.key}
                    disabled={match.isPending}
                    onClick={() => match.mutate({ kind: "account", account: c.key })}
                  >
                    {c.name}
                  </Button>
                ))}
              </div>
            </div>
          ) : null}
          <div className="border-t border-border pt-4">
            <Button variant="ghost" disabled={match.isPending} onClick={setAside}>
              Not the business's money: set it aside
            </Button>
          </div>
        </div>
      )}
    </Sheet>
  );
}

export function BankTab({ bid }: { bid: string }) {
  const accounts = useApi<Accounts>(bpath(bid, "/finance/bank/accounts"));
  const [show, setShow] = useTab(SHOW, "show");
  const lines = useList<BankLine>(bpath(bid, `/finance/bank/transactions?status=${show}`));
  // The counts and the list of what a line can be called come with any first page; this one is shared with the tab's badge.
  const toSort = useList<BankLine>(bpath(bid, "/finance/bank/transactions?status=unmatched"));
  const first = toSort.first as LinesFirst | undefined;
  const [openId, setOpen] = useParam("line");
  const [adding, setAdding] = useState(false);
  const inList = lines.rows?.find((l) => l.id === openId);
  const byId = useApi<BankLine>(openId && !inList ? bpath(bid, `/finance/bank/transactions/${openId}`) : null);
  const openLine = openId ? (inList ?? byId.data ?? null) : null;
  const names = Object.fromEntries(
    [...(first?.accounts?.out ?? []), ...(first?.accounts?.in ?? [])].map((c) => [c.key, c.name]),
  );
  const count = (s: string) => first?.counts?.[s] ?? 0;
  const quick = useAction(
    (v: { id: string; body: MatchBody }) => api.post(bpath(bid, `/finance/bank/transactions/${v.id}/match`), v.body),
    { invalidate: [bpath(bid, "/finance")], success: "Sorted" },
  );

  return (
    <>
      <Section title="Bank accounts" action={<Button onClick={() => setAdding(true)}>Add bank account</Button>} flush>
        <Help flush>
          Download the statement from your bank's site as a CSV or OFX file (up to 5 MB) and upload it here. The same
          statement twice adds nothing.
        </Help>
        <Loaded query={accounts} rows={1}>
          {(a) =>
            a.items.length ? (
              <ul className="divide-y divide-border border-t border-border">
                {a.items.map((x) => (
                  <AccountRow key={x.id} bid={bid} account={x} />
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={<Landmark className="size-5" aria-hidden />}
                title="No bank account yet"
                body="Add the bank account your business uses. Then upload its statements, and each line is matched to an invoice or a bill where that is certain."
                action={
                  <Button variant="primary" onClick={() => setAdding(true)}>
                    Add bank account
                  </Button>
                }
              />
            )
          }
        </Loaded>
      </Section>

      <Section
        title="Bank lines"
        subtitle="Each line of your statements. Say what the unsorted ones were, so the books match the bank."
        flush
      >
        <div className="px-5 pb-3">
          <Segmented
            size="sm"
            value={show}
            onChange={setShow}
            options={SHOW.map((s) => ({
              value: s,
              label: count(s) ? `${lineStatus(s).label} (${formatNumber(count(s))})` : lineStatus(s).label,
            }))}
          />
        </div>
        {lines.error ? (
          <div className="px-5 pb-5">
            <Note tone="critical">
              The bank lines could not be read.{" "}
              <button type="button" className="font-medium underline" onClick={() => lines.refetch()}>
                Try again
              </button>
            </Note>
          </div>
        ) : lines.rows === undefined ? (
          <p className="px-5 pb-5 text-sm text-muted-foreground">Reading the bank lines…</p>
        ) : (
          <DataTable
            label="Bank lines"
            rows={lines.rows}
            rowKey={(l) => l.id}
            onRowClick={(l) => setOpen(l.id)}
            hasMore={lines.hasMore}
            onMore={lines.more}
            loadingMore={lines.loadingMore}
            columns={[
              {
                header: "What the bank says",
                cell: (l) => (
                  <span className="block max-w-[26rem] truncate" title={l.description}>
                    {l.description || "No description"}
                  </span>
                ),
              },
              { header: "Date", cell: (l) => day(l.posted_on, true) },
              { header: "Amount", align: "right", cell: (l) => <Amount line={l} /> },
              show === "unmatched"
                ? {
                    header: "Looks like",
                    wide: true,
                    cell: (l) =>
                      l.suggestions[0] ? (
                        <Button
                          size="sm"
                          disabled={quick.isPending}
                          onClick={(e) => {
                            e.stopPropagation();
                            const s = l.suggestions[0] as Suggestion;
                            quick.mutate({ id: l.id, body: { kind: s.type, ref: s.id } });
                          }}
                        >
                          {suggestionWords(l.suggestions[0])}
                        </Button>
                      ) : (
                        <span className="text-muted-foreground">Open it to say what it was</span>
                      ),
                  }
                : {
                    header: "What it was",
                    cell: (l) => (l.matched ? matchedWords(l.matched, names) : "Set aside: not the business's money"),
                  },
            ]}
            empty={
              <EmptyState
                title={
                  show === "unmatched"
                    ? accounts.data?.items.length
                      ? count("matched") + count("ignored")
                        ? "Every bank line is sorted"
                        : "No bank lines yet"
                      : "No bank lines yet"
                    : show === "matched"
                      ? "Nothing sorted yet"
                      : "Nothing set aside"
                }
                body={
                  show === "unmatched"
                    ? count("matched") + count("ignored")
                      ? "Upload the next statement when you have it."
                      : "Upload your first statement above to see its lines here."
                    : show === "matched"
                      ? "Lines you have sorted, and the ones matched by themselves, are listed here."
                      : "Lines that were not the business's money are listed here."
                }
              />
            }
          />
        )}
      </Section>

      <AddAccount bid={bid} open={adding} onClose={() => setAdding(false)} />
      <SortSheet bid={bid} line={openLine} choices={first?.accounts} onClose={() => setOpen(null)} />
    </>
  );
}
