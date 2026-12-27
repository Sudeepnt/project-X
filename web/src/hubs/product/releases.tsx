/** What's new: say what is finished, and the customers who asked for it hear about it once you approve. */
import { Megaphone } from "lucide-react";
import { useState } from "react";
import { FormSheet, LoadedList, Section, useParam } from "@/components/kit";
import { Button, Card, EmptyState, Field, Input, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDay, formatNumber } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { OPEN_STAGES, refresh, useItems } from "./data";
import { itemPaths } from "./item-form";
import { contentPath, decisionsPath, productRecord } from "./links";
import type { Item, Published, Release } from "./types";
import { askedWord, Go, kindWord, StageBadge } from "./words";

export function ReleasesTab({ bid }: { bid: string }) {
  // "?announce=<item id>" opens the form with that item ticked; "new" opens it with nothing ticked.
  const [announce, setAnnounce] = useParam("announce");
  const [last, setLast] = useState<Published | null>(null);
  const releases = useList<Release>(bpath(bid, "/product/releases"));
  const start = (
    <Button variant="primary" onClick={() => setAnnounce("new")}>
      Tell customers what's new
    </Button>
  );
  return (
    <>
      {last ? <WhatHappensNow bid={bid} r={last} /> : null}
      <Section
        title="What's new"
        subtitle="Everything you finished and told customers about, latest first."
        action={start}
        flush
      >
        <LoadedList list={releases}>
          {(rows) =>
            rows.length ? (
              <ul className="divide-y divide-border border-t border-border" aria-label="What's new">
                {rows.map((r) => (
                  <li key={r.id} className="px-5 py-4">
                    <div className="flex flex-wrap items-baseline justify-between gap-x-4">
                      <h3 className="min-w-0 break-words text-sm font-semibold">{r.version}</h3>
                      <span className="text-[13px] text-muted-foreground">{formatDay(r.published_at)}</span>
                    </div>
                    <p className="mt-1 max-w-3xl whitespace-pre-wrap break-words text-sm text-foreground/80">
                      {r.notes}
                    </p>
                    {r.contents.length ? (
                      <ul className="mt-2 space-y-1 text-sm">
                        {r.contents.map((c) => (
                          <li key={c.id} className="break-words">
                            <Go to={productRecord(bid, c.id)}>{c.title}</Go>
                            <span className="text-[13px] text-muted-foreground"> · {kindWord(c.kind)}</span>
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </li>
                ))}
                {releases.hasMore ? (
                  <li className="px-5 py-3 text-center">
                    <Button variant="ghost" size="sm" loading={releases.loadingMore} onClick={() => releases.more()}>
                      Show more
                    </Button>
                  </li>
                ) : null}
              </ul>
            ) : (
              <EmptyState
                icon={<Megaphone className="size-6" aria-hidden />}
                title="Nothing announced yet"
                body="When something on your list is finished, say so here. It is marked as out, and a message is drafted for each customer who asked for it."
                action={start}
              />
            )
          }
        </LoadedList>
      </Section>
      {announce ? (
        <AnnounceSheet
          bid={bid}
          first={announce}
          onClose={() => setAnnounce(null)}
          onDone={(r) => {
            setLast(r);
            setAnnounce(null);
          }}
        />
      ) : null}
    </>
  );
}

function WhatHappensNow({ bid, r }: { bid: string; r: Published }) {
  const n = r.messages_to_approve;
  return (
    <Card className="mb-5 px-5 py-4 text-sm" role="status">
      <p className="font-medium">“{r.version}” is out.</p>
      <p className="mt-1 text-foreground/80">
        {n === 0
          ? "No customer was waiting to hear about it, so there is nobody to write to."
          : n === 1
            ? "One customer asked for this. A message to them is being drafted and waits for your yes. Nothing is sent before that."
            : `Customer questions this answers: ${formatNumber(n)}. A message for each is being drafted and waits for your yes. Nothing is sent before that.`}{" "}
        {n > 0 ? <Go to={decisionsPath(bid)}>See what waits for your yes</Go> : null}
      </p>
      <p className="mt-1 text-[13px] text-muted-foreground">
        If you have connected an account to post from, a draft post is started too, in{" "}
        <Go to={contentPath(bid)}>Content</Go>.
      </p>
    </Card>
  );
}

const ORDER = ["building", "planned", "idea"];
const rank = (i: Item) => (ORDER.includes(i.status) ? ORDER.indexOf(i.status) : ORDER.length);

function AnnounceSheet({
  bid,
  first,
  onClose,
  onDone,
}: {
  bid: string;
  first: string;
  onClose: () => void;
  onDone: (r: Published) => void;
}) {
  const [version, setVersion] = useState("");
  const [notes, setNotes] = useState("");
  const [picked, setPicked] = useState<string[]>(first === "new" ? [] : [first]);
  const [find, setFind] = useState("");
  const items = useItems(bid, OPEN_STAGES);
  // The one we came from may be finished already (an old link): only what is still on the list counts as ticked.
  const { rows, hasMore } = items;
  const ticked = rows && !hasMore ? picked.filter((id) => rows.some((r) => r.id === id)) : picked;
  const publish = useAction(
    () =>
      api.post<Published>(bpath(bid, "/product/releases"), {
        version: version.trim(),
        notes: notes.trim(),
        item_ids: ticked,
      }),
    {
      invalidate: refresh(bid, "/product/releases", "/decisions", ...itemPaths),
      success: "It is out",
      onSuccess: onDone,
    },
  );
  const toggle = (id: string) =>
    setPicked((now) => (now.includes(id) ? now.filter((x) => x !== id) : now.length < 200 ? [...now, id] : now));
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Tell customers what's new"
      subtitle="What you tick is marked as out now. This cannot be undone."
      submit="Mark as out and draft the messages"
      pending={publish.isPending}
      disabled={!version.trim() || !notes.trim() || !ticked.length}
      onSubmit={() => publish.mutate()}
    >
      <Field label="Give it a name" hint="A name or a number: “Spring menu”, “December update”, “2.1”.">
        {(id) => <Input id={id} value={version} maxLength={40} required onChange={(e) => setVersion(e.target.value)} />}
      </Field>
      <Field
        label="What changed, in words customers will read"
        hint="The first lines go into the message to each customer who asked."
      >
        {(id) => (
          <Textarea
            id={id}
            className="min-h-28"
            value={notes}
            maxLength={10000}
            required
            onChange={(e) => setNotes(e.target.value)}
          />
        )}
      </Field>
      <fieldset>
        <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">What is finished?</legend>
        <LoadedList list={items} rows={3}>
          {(all) => {
            const word = find.trim().toLowerCase();
            const shown = [...all]
              .sort((a, b) => rank(a) - rank(b))
              .filter((i) => i.title.toLowerCase().includes(word));
            if (!all.length)
              return (
                <p className="rounded-xl bg-muted px-3.5 py-2.5 text-sm text-foreground/80">
                  Nothing is on your list. Add it under Ideas and plans first, then come back here.
                </p>
              );
            return (
              <>
                {all.length > 8 ? (
                  <Input
                    aria-label="Find on the list"
                    placeholder="Find on the list"
                    className="mb-2"
                    value={find}
                    onChange={(e) => setFind(e.target.value)}
                  />
                ) : null}
                <ul className="max-h-72 divide-y divide-border overflow-y-auto rounded-xl ring-1 ring-border">
                  {shown.map((i) => (
                    <li key={i.id}>
                      <label className="flex cursor-pointer items-start gap-3 px-3.5 py-2.5 hover:bg-muted">
                        <input
                          type="checkbox"
                          className="mt-1 size-4 shrink-0 accent-primary"
                          checked={ticked.includes(i.id)}
                          onChange={() => toggle(i.id)}
                        />
                        <span className="min-w-0 flex-1">
                          <span className="line-clamp-2 break-words text-sm">{i.title}</span>
                          <span className="block text-[13px] text-muted-foreground">
                            Asked by: {askedWord(i.requesters)}
                          </span>
                        </span>
                        <StageBadge value={i.status} kind={i.kind} />
                      </label>
                    </li>
                  ))}
                  {shown.length ? null : (
                    <li className="px-3.5 py-3 text-sm text-muted-foreground">Nothing matches.</li>
                  )}
                </ul>
                {items.hasMore ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="mt-2"
                    loading={items.loadingMore}
                    onClick={() => items.more()}
                  >
                    Show more
                  </Button>
                ) : null}
              </>
            );
          }}
        </LoadedList>
      </fieldset>
    </FormSheet>
  );
}
