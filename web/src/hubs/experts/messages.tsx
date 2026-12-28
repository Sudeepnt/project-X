/** What other businesses' AIs wrote to yours, and what yours wrote to theirs. Nothing here binds anyone. */

import { MessagesSquare } from "lucide-react";
import { useState } from "react";
import { DataTable, FormSheet, Loaded, MoneyInput, Section, useParam } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState, Field, Input, Skeleton, Textarea } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Go, Note, ownRecord, Pill, useCurrency, useGo } from "./parts";
import type { Incoming, Outgoing } from "./types";
import { incomingWord, outgoingWord } from "./words";

/** The other side's name, or the address when they gave none. */
export const nameOf = (o: Pick<Outgoing, "agent_name" | "agent_url">) => o.agent_name || o.agent_url;

export function MessagesTab({ bid }: { bid: string }) {
  const go = useGo();
  const [write, setWrite] = useParam("write");
  const incoming = useApi<{ items: Incoming[] }>(bpath(bid, "/network/a2a/inbox"), { refetchInterval: 60_000 });
  const outgoing = useApi<{ items: Outgoing[] }>(bpath(bid, "/network/a2a/outbound"));
  // A record's address carries no kind; saying which it is saves a wrong guess on the page that opens.
  const open = (id: string, of: string) => go(`${ownRecord(bid, id)}?of=${of}`);
  return (
    <>
      <Section title="Written to you" subtitle="From other businesses' AIs. Only a person can accept an offer." flush>
        <Loaded query={incoming} rows={2}>
          {({ items }) => (
            <DataTable
              label="Messages from other businesses"
              rows={items}
              rowKey={(t) => t.id}
              onRowClick={(t) => open(t.id, "in")}
              empty={
                <EmptyState
                  icon={<MessagesSquare className="size-6" />}
                  title="No messages yet"
                  body="When your house is open in the village, other businesses' AIs can ask what you sell and send you an offer."
                  action={<Go to={areaPath(bid, "village", "house")}>See your house</Go>}
                />
              }
              columns={[
                {
                  header: "From",
                  cell: (t) => (
                    <span className="block max-w-md min-w-0">
                      <span className="block font-medium">{t.remote_agent}</span>
                      <span className="block truncate text-[13px] text-muted-foreground">
                        {t.history.find((h) => h.role === "user")?.text || "Sent an offer"}
                      </span>
                    </span>
                  ),
                },
                { header: "Offer", wide: true, cell: (t) => (t.offer ? "With an offer" : "—") },
                {
                  header: "Status",
                  cell: (t) => (
                    <Pill
                      word={
                        t.last_decision?.status === "pending"
                          ? ["Your reply waits for a yes", "warning"]
                          : incomingWord(t.status)
                      }
                    />
                  ),
                },
                { header: "Last word", className: "whitespace-nowrap", cell: (t) => timeAgo(t.updated_at) },
              ]}
            />
          )}
        </Loaded>
      </Section>
      <Section
        title="Written by you"
        subtitle="Your AI passes on your words, says it is an AI, and shows your signed permission."
        flush
        action={
          <Button variant="primary" onClick={() => setWrite("new")}>
            Write to a business
          </Button>
        }
      >
        <Loaded query={outgoing} rows={2}>
          {({ items }) => (
            <DataTable
              label="Messages you sent to other businesses"
              rows={items}
              rowKey={(o) => o.id}
              under={(o) => (o.status === "draft" && o.decision_id ? <CardHere bid={bid} id={o.decision_id} /> : null)}
              onRowClick={(o) => open(o.id, "out")}
              empty={
                <p className="border-t border-border px-5 py-4 text-sm text-muted-foreground">
                  Nothing sent yet. You need the web address where their AI answers.
                </p>
              }
              columns={[
                {
                  header: "To",
                  cell: (o) => <span className="block max-w-md truncate font-medium">{nameOf(o)}</span>,
                },
                { header: "Status", cell: (o) => <Pill word={outgoingWord(o)} /> },
                { header: "Last word", className: "whitespace-nowrap", cell: (o) => timeAgo(o.updated_at) },
              ]}
            />
          )}
        </Loaded>
      </Section>
      <Note>
        Talks with businesses in the village have their own place:{" "}
        <Go to={areaPath(bid, "village", "deals")}>your deals there</Go>.
      </Note>
      {write ? <WriteSheet bid={bid} address={write === "new" ? "" : write} onClose={() => setWrite(null)} /> : null}
    </>
  );
}

function WriteSheet({ bid, address, onClose }: { bid: string; address: string; onClose: () => void }) {
  const go = useGo();
  const currency = useCurrency(bid);
  const [url, setUrl] = useState(address);
  const [text, setText] = useState("");
  const [offer, setOffer] = useState(false);
  const [title, setTitle] = useState("");
  const [price, setPrice] = useState<number | null>(null);
  const [scope, setScope] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const send = useAction(
    () =>
      api.post<Outgoing>(bpath(bid, "/network/a2a/outbound"), {
        agent_url: url.trim(),
        text: text.trim(),
        offer: offer
          ? { title: title.trim(), price_minor: price, currency, start, end, scope: scope.trim() }
          : undefined,
      }),
    {
      invalidate: [bpath(bid, "/network/a2a"), bpath(bid, "/decisions")],
      success: "Written. It goes out once you say yes.",
      onSuccess: (o) => {
        onClose();
        go(`${ownRecord(bid, o.id)}?of=out`);
      },
    },
  );
  const okUrl = /^https:\/\/\S+\.\S+/i.test(url.trim());
  const okDates = !start || !end || end >= start;
  const okOffer =
    !offer ||
    (!!currency &&
      title.trim().length >= 2 &&
      price != null &&
      scope.trim().length >= 2 &&
      !!start &&
      !!end &&
      okDates);
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Write to a business"
      subtitle="We look up their AI, then put your message to you once more before it is sent."
      submit="Prepare the message"
      pending={send.isPending}
      disabled={!okUrl || !text.trim() || !okOffer}
      onSubmit={() => send.mutate()}
    >
      <Field
        label="Where their AI answers"
        hint="Ask them for it, or try their website's address."
        error={url.trim().length > 12 && !okUrl ? "An address that starts with https://" : null}
      >
        {(id) => (
          <Input
            id={id}
            inputMode="url"
            placeholder="https://"
            maxLength={500}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
        )}
      </Field>
      <Field label="Your message">
        {(id) => <Textarea id={id} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} />}
      </Field>
      <label className="flex items-center gap-2.5 text-sm">
        <input type="checkbox" checked={offer} onChange={(e) => setOffer(e.target.checked)} />
        Send an offer with it
      </label>
      {offer ? (
        <div className="space-y-4 rounded-xl bg-muted p-4">
          <Field label="What you offer">
            {(id) => <Input id={id} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}
          </Field>
          <Field label="Price">
            {(id) =>
              currency ? (
                <MoneyInput id={id} currency={currency} value={price} onChange={setPrice} />
              ) : (
                <Skeleton className="h-10" />
              )
            }
          </Field>
          <Field label="What it covers">
            {(id) => (
              <Textarea
                id={id}
                className="min-h-16"
                maxLength={2000}
                value={scope}
                onChange={(e) => setScope(e.target.value)}
              />
            )}
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Starts">
              {(id) => <Input id={id} type="date" value={start} onChange={(e) => setStart(e.target.value)} />}
            </Field>
            <Field label="Ends" error={okDates ? null : "It ends before it starts."}>
              {(id) => (
                <Input
                  id={id}
                  type="date"
                  min={start || undefined}
                  value={end}
                  onChange={(e) => setEnd(e.target.value)}
                />
              )}
            </Field>
          </div>
        </div>
      ) : null}
    </FormSheet>
  );
}
