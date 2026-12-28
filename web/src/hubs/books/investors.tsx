/** Investors: who gets the monthly update, the updates themselves, and the data room with its share links. */

import { Send, X } from "lucide-react";
import { useEffect, useState } from "react";
import { DataTable, Loaded, Section, useParam } from "@/components/kit";
import { HandHere } from "@/components/review";
import { Badge, Button, EmptyState, Field, Input, Sheet, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { DataRoom } from "./room";
import { Note, TextLink, useApprove } from "./shared";
import type { InvestorUpdate } from "./types";
import { cardPath, monthName, updateStatus } from "./words";

/* ------------------------------------------------------------------ who gets the updates */

function InvestorList({ bid }: { bid: string }) {
  const list = useApi<{ emails: string[] }>(bpath(bid, "/finance/investors"));
  const [email, setEmail] = useState("");
  const save = useAction((emails: string[]) => api.put(bpath(bid, "/finance/investors"), { emails }), {
    invalidate: [bpath(bid, "/finance/investors")],
    success: "Investor list saved",
    onSuccess: () => setEmail(""),
  });
  return (
    <Section
      title="Who gets your updates"
      subtitle="Each time a month is closed, a short update is drafted for these people. It is sent only after you have read it and said yes."
    >
      <Loaded query={list} rows={1}>
        {(d) => (
          <>
            {d.emails.length ? (
              <ul className="mb-4 flex flex-wrap gap-2">
                {d.emails.map((e) => (
                  <li
                    key={e}
                    className="inline-flex items-center gap-1 rounded-full bg-muted py-1 ps-3 pe-1 text-[13px]"
                  >
                    <span className="break-all">{e}</span>
                    <button
                      type="button"
                      aria-label={`Remove ${e}`}
                      disabled={save.isPending}
                      className="rounded-full p-1 text-muted-foreground hover:bg-accent hover:text-foreground"
                      onClick={() => save.mutate(d.emails.filter((x) => x !== e))}
                    >
                      <X className="size-3.5" aria-hidden />
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mb-4 text-sm text-muted-foreground">
                Nobody yet. Add at least one address and an update is drafted when the next month is closed.
              </p>
            )}
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(ev) => {
                ev.preventDefault();
                const next = email.trim();
                if (next && !d.emails.includes(next)) save.mutate([...d.emails, next]);
              }}
            >
              <Field label="Add an investor's email" className="min-w-0 flex-1 basis-64">
                {(id) => (
                  <Input
                    id={id}
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@fund.example"
                  />
                )}
              </Field>
              <Button type="submit" loading={save.isPending} disabled={!email.trim()}>
                Add to the list
              </Button>
            </form>
          </>
        )}
      </Loaded>
    </Section>
  );
}

/* ------------------------------------------------------------------ the updates */

function UpdateSheet({ bid, item, onClose }: { bid: string; item: InvestorUpdate | undefined; onClose: () => void }) {
  const card = useApi<{ status: string }>(item?.decision_id ? bpath(bid, `/decisions/${item.decision_id}`) : null);
  const [text, setText] = useState("");
  // biome-ignore lint/correctness/useExhaustiveDependencies: a different update starts from its own text
  useEffect(() => {
    setText(item?.text ?? "");
  }, [item?.id]);
  const send = useApprove(bid, "Sending the update to your investors", onClose);
  const draft = item?.status === "draft";
  const pending = card.data?.status === "pending";
  return (
    <Sheet
      open={!!item}
      onOpenChange={(o) => !o && onClose()}
      title={item ? `Investor update, ${monthName(item.period)}` : "Investor update"}
      subtitle={item?.subject}
    >
      {!item ? null : !draft ? (
        <div className="space-y-4">
          <Note tone="good">
            {item.recipients === 1 ? "Sent to 1 investor" : `Sent to ${formatNumber(item.recipients)} investors`}
            {item.sent_at ? ` on ${formatDateTime(item.sent_at)}.` : "."}
          </Note>
          <p className="whitespace-pre-wrap text-sm leading-relaxed">{item.text}</p>
        </div>
      ) : (
        <div className="space-y-4">
          <Field
            label="What your investors will read"
            hint="The numbers come from the closed month. Fill in what went well, what was hard and where they can help."
          >
            {(id) => (
              <Textarea
                id={id}
                value={text}
                onChange={(e) => setText(e.target.value)}
                className="min-h-[22rem] text-sm"
              />
            )}
          </Field>
          {item.decision_id && pending ? (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <HandHere bid={bid} id={item.decision_id} onSent={onClose} className="w-auto flex-1 basis-72" />
              <Button
                variant="primary"
                icon={<Send className="size-4" aria-hidden />}
                loading={send.isPending}
                disabled={!text.trim()}
                onClick={async () => {
                  const sure = await ask({
                    title: "Send this update to your investors?",
                    body: "It is emailed to everyone on your investor list as it reads now. It cannot be taken back.",
                    confirmLabel: "Send the update",
                  });
                  if (sure) send.mutate({ id: item.decision_id as string, body: { payload_patch: { text } } });
                }}
              >
                Send to investors
              </Button>
            </div>
          ) : item.decision_id && card.data ? (
            <Note>
              This update is not waiting to be sent any more: its card was answered.{" "}
              <TextLink to={cardPath(bid, item.decision_id)}>See what happened</TextLink>
            </Note>
          ) : null}
        </div>
      )}
    </Sheet>
  );
}

function Updates({ bid }: { bid: string }) {
  const updates = useApi<{ items: InvestorUpdate[] }>(bpath(bid, "/finance/investor-updates"));
  const [openId, setOpen] = useParam("update");
  return (
    <Section title="Updates" subtitle="One a month, drafted from the closed month's numbers." flush>
      <Loaded query={updates} rows={1}>
        {(d) => (
          <>
            <DataTable
              label="Investor updates"
              rows={d.items}
              rowKey={(u) => u.id}
              onRowClick={(u) => setOpen(u.id)}
              columns={[
                { header: "Month", cell: (u) => monthName(u.period) },
                {
                  header: "Status",
                  cell: (u) => <Badge tone={updateStatus(u.status).tone}>{updateStatus(u.status).label}</Badge>,
                },
                {
                  header: "Sent to",
                  cell: (u) =>
                    u.status !== "sent"
                      ? "Not sent yet"
                      : u.recipients === 1
                        ? "1 investor"
                        : `${formatNumber(u.recipients)} investors`,
                },
                {
                  header: "",
                  align: "right",
                  wide: true,
                  cell: (u) => (
                    <span className="font-medium text-link">{u.status === "draft" ? "Write and send" : "Read"}</span>
                  ),
                },
              ]}
              empty={
                <EmptyState
                  icon={<Send className="size-5" aria-hidden />}
                  title="No update yet"
                  body="A draft appears here each time a month is closed, as long as at least one investor is on your list."
                  action={<TextLink to={`/b/${bid}/books?tab=month`}>Go to month end</TextLink>}
                />
              }
            />
            <UpdateSheet bid={bid} item={d.items.find((u) => u.id === openId)} onClose={() => setOpen(null)} />
          </>
        )}
      </Loaded>
    </Section>
  );
}

export function InvestorsTab({ bid }: { bid: string }) {
  return (
    <>
      <InvestorList bid={bid} />
      <Updates bid={bid} />
      <DataRoom bid={bid} />
    </>
  );
}
