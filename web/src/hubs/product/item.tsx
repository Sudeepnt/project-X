/** One idea or problem: what it is, who asked, how big, how far along, and its write-up. */
import { useEffect, useState } from "react";
import { Facts, Loaded, Section } from "@/components/kit";
import { Badge, Button, Field, PageHeader, Select, Spinner } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatDay, formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { refresh, useCockpit } from "./data";
import { ItemForm, itemPaths } from "./item-form";
import { announcePath, contactPath, productPath, questionPath } from "./links";
import type { Item, WholeItem } from "./types";
import {
  askedWord,
  Back,
  fixedWord,
  Go,
  HOW_BAD_CHOICES,
  kindWord,
  Note,
  SIZES,
  StageBadge,
  sizeWord,
  useGo,
} from "./words";

export function ItemPage({ bid, id }: { bid: string; id: string }) {
  const [watch, setWatch] = useState(false);
  const item = useApi<WholeItem>(bpath(bid, `/product/items/${id}`), { refetchInterval: watch ? 2500 : undefined });
  const drafting = item.data?.spec_status === "drafting";
  useEffect(() => setWatch(drafting), [drafting]);
  const problem = item.data?.kind === "bug";
  return (
    <div>
      <Back bid={bid} tab={problem ? "problems" : "ideas"}>
        {problem ? "Problems" : "Ideas and plans"}
      </Back>
      <Loaded query={item}>{(i) => <ItemView bid={bid} i={i} />}</Loaded>
    </div>
  );
}

const NEXT: Record<string, { to: string; label: string; done: string }> = {
  idea: { to: "planned", label: "Plan it", done: "Planned" },
  planned: { to: "building", label: "Start on it", done: "In progress" },
};

function ItemView({ bid, i }: { bid: string; i: WholeItem }) {
  const [editing, setEditing] = useState(false);
  const go = useGo();
  const currency = useCockpit(bid).data?.business.currency;
  const again = refresh(bid, ...itemPaths);
  const change = useAction(
    (v: { body: Partial<Item>; done: string }) =>
      api.patch<Item>(bpath(bid, `/product/items/${i.id}`), v.body).then(() => v.done),
    { invalidate: again, success: (done) => done },
  );
  const rate = useAction((severity: string) => api.put(bpath(bid, `/product/bugs/${i.id}`), { severity }), {
    invalidate: again,
    success: "Saved. The date to fix it by has moved to match.",
  });
  const move = (status: string, done: string) => change.mutate({ body: { status }, done });
  const drop = async () => {
    const sure = await ask({
      title: "Decide not to do this?",
      body: "It leaves the list. It is kept under “Not doing”, so you can bring it back.",
      confirmLabel: "Not doing it",
    });
    if (sure) move("wont_do", "Moved to “Not doing”");
  };
  const open = i.status !== "shipped" && i.status !== "wont_do";
  const next = NEXT[i.status];
  const finish = () => go(announcePath(bid, i.id));
  return (
    <>
      <PageHeader
        title={<span className="line-clamp-4 break-words">{i.title}</span>}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <StageBadge value={i.status} kind={i.kind} />
            <Badge>{kindWord(i.kind)}</Badge>
            {i.bug?.overdue ? <Badge tone="critical">Past its date</Badge> : null}
          </span>
        }
        actions={
          <>
            <Button onClick={() => setEditing(true)}>Change</Button>
            {i.status === "wont_do" ? (
              <Button variant="primary" loading={change.isPending} onClick={() => move("idea", "Back on the list")}>
                Bring it back
              </Button>
            ) : null}
            {open ? (
              <Button variant="ghost" onClick={drop}>
                Not doing it
              </Button>
            ) : null}
            {next ? (
              <Button variant="primary" loading={change.isPending} onClick={() => move(next.to, next.done)}>
                {next.label}
              </Button>
            ) : open ? (
              <Button variant="primary" onClick={finish}>
                It is done
              </Button>
            ) : null}
          </>
        }
      />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="min-w-0">
          <Section title="What it is about">
            {i.description ? (
              <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">{i.description}</p>
            ) : (
              <p className="text-sm text-muted-foreground">
                {i.kind === "bug"
                  ? "Nothing more is written here yet. Choose Change to say what goes wrong, and when."
                  : "Nothing more is written here yet. Choose Change to say what it is for and who it helps."}
              </p>
            )}
          </Section>
          {open || i.spec || i.spec_status === "drafting" ? <WriteUp bid={bid} i={i} /> : null}
          <Section title="Who asked" subtitle="Questions customers sent you that this answers.">
            {i.asked_by.length ? (
              <ul className="divide-y divide-border">
                {i.asked_by.map((a) => {
                  const question = questionPath(bid, a.ticket_id);
                  const person = a.contact_id ? contactPath(bid, a.contact_id) : null;
                  const who = a.customer_name ?? "Someone we have no name for";
                  return (
                    <li key={a.ticket_id} className="py-3 first:pt-0 last:pb-0">
                      <p className="break-words text-sm">{question ? <Go to={question}>{a.subject}</Go> : a.subject}</p>
                      <p className="mt-0.5 text-[13px] text-muted-foreground">
                        {person ? <Go to={person}>{who}</Go> : who} · {formatDate(a.at)}
                      </p>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">
                No customer has asked for this yet. When one does, their question is linked here by itself.
              </p>
            )}
          </Section>
        </div>
        <div className="min-w-0">
          <Section title="At a glance">
            <div className="space-y-4">
              {open ? (
                <Field label="Size of the job">
                  {(id) => (
                    <Select
                      id={id}
                      value={i.effort}
                      disabled={change.isPending}
                      onChange={(e) =>
                        change.mutate({
                          body: { effort: Number(e.target.value) },
                          done: "Saved. Its place on the list may have moved.",
                        })
                      }
                    >
                      {SIZES.map((s) => (
                        <option key={s.value} value={s.value}>
                          {s.label}
                        </option>
                      ))}
                    </Select>
                  )}
                </Field>
              ) : null}
              {open && i.bug ? (
                <Field label="How bad is it?" hint="Counted from the day it was reported.">
                  {(id) => (
                    <Select
                      id={id}
                      value={i.bug?.severity}
                      disabled={rate.isPending}
                      onChange={(e) => rate.mutate(e.target.value)}
                    >
                      {HOW_BAD_CHOICES.map((s) => (
                        <option key={s.value} value={s.value}>
                          {s.label}
                        </option>
                      ))}
                    </Select>
                  )}
                </Field>
              ) : null}
              <Facts
                rows={[
                  ["Asked by", askedWord(i.requesters)],
                  [
                    "What they have paid you",
                    i.value_minor > 0 && currency ? formatMoney(i.value_minor, currency) : null,
                  ],
                  ["Size of the job", open ? null : sizeWord(i.effort)],
                  ["Fix by", open && i.bug ? formatDay(i.bug.fix_by) : null],
                  ["Fixed", i.bug && i.bug.days_to_fix !== null ? fixedWord(i.bug.days_to_fix) : null],
                  ["Added", i.created_at ? formatDate(i.created_at) : null],
                  ["Out since", i.status === "shipped" ? formatDate(i.shipped_at) : null],
                  [
                    "Announced in",
                    i.release ? (
                      <Go key="r" to={productPath(bid, "releases")}>
                        {i.release.version}
                      </Go>
                    ) : null,
                  ],
                ]}
              />
            </div>
          </Section>
        </div>
      </div>
      {editing ? <ItemForm bid={bid} item={i} onClose={() => setEditing(false)} /> : null}
    </>
  );
}

/* ------------------------------------------------------------------ the write-up */

/** The fixed headings of a write-up, in words anyone can follow. */
const HEADINGS: Record<string, string> = {
  Problem: "The problem",
  Proposal: "What to do",
  "Acceptance criteria": "How we know it is done",
  "Test plan": "How to check it",
  Risks: "What could go wrong",
};

function WriteUp({ bid, i }: { bid: string; i: WholeItem }) {
  const write = useAction(() => api.post(bpath(bid, `/product/items/${i.id}/spec`)), {
    invalidate: refresh(bid, "/product/items"),
  });
  // If it is still being written after a minute and a half, something went wrong: offer to ask again.
  const drafting = i.spec_status === "drafting";
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    setSlow(false);
    if (!drafting) return;
    const t = setTimeout(() => setSlow(true), 90_000);
    return () => clearTimeout(t);
  }, [drafting]);
  const again = async () => {
    const sure = await ask({
      title: "Write it up again?",
      body: "The write-up you see now is replaced.",
      confirmLabel: "Write it again",
    });
    if (sure) write.mutate();
  };
  return (
    <Section
      title="The write-up"
      subtitle="What to do and how to tell it is done, for whoever takes the job."
      action={
        i.spec && !drafting ? (
          <Button size="sm" loading={write.isPending} onClick={again}>
            Write it again
          </Button>
        ) : null
      }
    >
      {drafting ? (
        <div className="space-y-3">
          <p className="flex items-center gap-2 text-sm text-foreground/80" role="status">
            <Spinner className="size-4" /> The AI is writing it up. This takes a moment.
          </p>
          {slow ? (
            <Note>
              It is taking longer than it should.{" "}
              <Button variant="plain" onClick={() => write.mutate()}>
                Ask again
              </Button>
            </Note>
          ) : null}
        </div>
      ) : i.spec ? (
        <div className="space-y-1">
          <p className="mb-3 text-[13px] text-muted-foreground">
            Written by the AI. Read it before anyone relies on it.
          </p>
          {i.spec.split("\n").map((line, n) => {
            const heading = HEADINGS[line.trim()];
            const key = `${n}-${line.slice(0, 12)}`;
            if (heading)
              return (
                <h3 key={key} className="pt-3 text-sm font-semibold first:pt-0">
                  {heading}
                </h3>
              );
            if (!line.trim()) return null;
            return (
              <p key={key} className="break-words text-sm leading-relaxed">
                {line.startsWith("- ") ? `• ${line.slice(2)}` : line}
              </p>
            );
          })}
        </div>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="max-w-md text-sm text-muted-foreground">
            Not written up yet. The AI can turn what customers said into a short plan.
          </p>
          <Button loading={write.isPending} onClick={() => write.mutate()}>
            Ask the AI to write it up
          </Button>
        </div>
      )}
    </Section>
  );
}
