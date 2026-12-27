/** Test an idea before building it: a page where people sign up, and real conversations. */
import { ExternalLink, Lightbulb, MessageCircle, Plus } from "lucide-react";
import { useState } from "react";
import { FormSheet, Loaded, LoadedList, Section, Stat, Stats } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Segmented, Select, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatDateTime, formatDay, formatNumber, formatPercent } from "@/lib/format";
import { bpath, gpath, useAction, useApi, useList } from "@/lib/queries";
import { Back, Bar, Go, herePath, hubPath, NotHere, Notice, Pill, touched } from "./parts";
import type { Idea, LandingPage } from "./types";
import { ideaWord, outcomeWord } from "./words";

const CHECKS = "/strategy/demand-checks";

function leftText(i: Idea): string {
  if (i.status === "passed" || i.status === "failed")
    return i.result?.decided_on ? `Decided on ${formatDay(i.result.decided_on)}` : "Decided";
  if (i.status === "stopped") return "You stopped this one";
  const days = i.progress?.days_left ?? 0;
  if (days < 0) return "Its time is up";
  if (days === 0) return "Last day";
  return days === 1 ? "One day left" : `${days} days left`;
}

/** The pages people can sign up on, to choose from. */
function PagePicker({ bid, value, onChange }: { bid: string; value: string; onChange: (id: string) => void }) {
  const pages = useList<LandingPage>(gpath(bid, "/landing-pages"));
  return (
    <Field
      label="Which page counts the sign-ups?"
      hint={
        <>
          Everyone who signed up on that page counts, also before today. No page yet?{" "}
          <Go to={areaPath(bid, "website", "campaigns")}>Make one</Go>, then come back.
        </>
      }
    >
      {(id) => (
        <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">{pages.rows ? "No page yet" : "Loading"}</option>
          {(pages.rows ?? []).map((p) => (
            <option key={p.id} value={p.id}>
              {p.status === "published" ? p.title : `${p.title} (not published)`}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}

const whole = (s: string) => s.replace(/\D/g, "").slice(0, 6);

function NewIdea({ bid, onClose }: { bid: string; onClose: () => void }) {
  const [idea, setIdea] = useState("");
  const [promise, setPromise] = useState("");
  const [page, setPage] = useState("");
  const [signups, setSignups] = useState("100");
  const [talks, setTalks] = useState("3");
  const [days, setDays] = useState("30");
  const length = Number(days);
  const start = useAction(
    () =>
      api.post(bpath(bid, CHECKS), {
        idea: idea.trim(),
        promise: promise.trim(),
        landing_page_id: page || null,
        target_signups: Number(signups),
        target_conversations: Number(talks),
        days: length,
      }),
    { invalidate: touched(bid), success: "The test is running", onSuccess: onClose },
  );
  const ready =
    idea.trim().length >= 3 &&
    promise.trim().length >= 3 &&
    Number(signups) >= 1 &&
    Number(signups) <= 100_000 &&
    talks !== "" &&
    Number(talks) <= 100 &&
    length >= 7 &&
    length <= 180;
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Test a new idea"
      subtitle="Find out if anyone wants it before you spend money building it."
      submit="Start the test"
      pending={start.isPending}
      disabled={!ready}
      onSubmit={() => start.mutate()}
    >
      <Field label="What is the idea?">
        {(id) => (
          <Input
            id={id}
            maxLength={300}
            placeholder="A monthly box for people at home"
            value={idea}
            onChange={(e) => setIdea(e.target.value)}
          />
        )}
      </Field>
      <Field label="What would you promise a buyer?" hint="One sentence, the way you would say it to them.">
        {(id) => (
          <Textarea id={id} rows={2} maxLength={300} value={promise} onChange={(e) => setPromise(e.target.value)} />
        )}
      </Field>
      <PagePicker bid={bid} value={page} onChange={setPage} />
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Sign-ups to reach">
          {(id) => (
            <Input id={id} inputMode="numeric" value={signups} onChange={(e) => setSignups(whole(e.target.value))} />
          )}
        </Field>
        <Field label="Good talks to have">
          {(id) => (
            <Input id={id} inputMode="numeric" value={talks} onChange={(e) => setTalks(whole(e.target.value))} />
          )}
        </Field>
        <Field label="Days to do it in" error={days && (length < 7 || length > 180) ? "7 to 180 days" : null}>
          {(id) => <Input id={id} inputMode="numeric" value={days} onChange={(e) => setDays(whole(e.target.value))} />}
        </Field>
      </div>
      <p className="text-[13px] text-muted-foreground">
        It passes when both are reached, and fails when the days run out first. You are told either way.
      </p>
    </FormSheet>
  );
}

function Progress({ idea }: { idea: Idea }) {
  const p = idea.progress;
  const lines = [
    { key: "s", have: p?.signups ?? 0, want: idea.target_signups, text: "sign-ups" },
    { key: "c", have: p?.conversations ?? 0, want: idea.target_conversations, text: "good talks" },
  ];
  return (
    <div className="mt-3 grid gap-x-6 gap-y-3 sm:grid-cols-2">
      {lines.map((l) => (
        <div key={l.key}>
          <p className="mb-1 text-[13px] text-foreground/80 tabular">
            {formatNumber(l.have)} of {formatNumber(l.want)} {l.text}
          </p>
          <Bar share={l.want ? l.have / l.want : 1} tone={l.have >= l.want ? "good" : "accent"} />
        </div>
      ))}
    </div>
  );
}

export function IdeasTab({ bid }: { bid: string }) {
  const list = useList<Idea>(bpath(bid, CHECKS));
  const entry = useApi<{ admitted: boolean; earning: boolean; why: string }>(bpath(bid, "/strategy/entry")).data;
  const [adding, setAdding] = useState(false);
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Test a new idea
    </Button>
  );
  return (
    <>
      {entry ? (
        <Notice tone={entry.admitted ? "neutral" : "warning"}>
          {entry.admitted ? (
            <>
              <span className="font-medium text-foreground">
                Your business has shown that people want what it sells.
              </span>{" "}
              {entry.why}
            </>
          ) : (
            <>
              <span className="font-medium">Show that people want it first.</span> A business here either earns already
              or has passed one of these tests: a page with 100 sign-ups, and 3 real conversations.
            </>
          )}
        </Notice>
      ) : null}
      <Section
        title="Ideas you are testing"
        subtitle="Before you build something new: does anyone want it?"
        action={list.rows?.length ? add : undefined}
        flush
      >
        <LoadedList list={list}>
          {(rows) =>
            rows.length ? (
              <ul className="divide-y divide-border border-t border-border">
                {rows.map((i) => (
                  <li key={i.id} className="px-5 py-4">
                    <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
                      <p className="min-w-0 text-sm font-medium break-words">
                        <Go to={herePath(bid, i.id)}>{i.idea}</Go>
                      </p>
                      <Pill word={ideaWord(i.status)} />
                    </div>
                    <p className="mt-0.5 text-sm text-foreground/80 break-words">“{i.promise}”</p>
                    <Progress idea={i} />
                    <p className="mt-2 text-[13px] text-muted-foreground">{leftText(i)}</p>
                    {i.status === "running" && !i.landing_page_id ? (
                      <p className="mt-1 text-[13px] text-warning">
                        No sign-up page is linked, so sign-ups can't be counted and this can't pass yet.
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={<Lightbulb className="size-5" aria-hidden />}
                title="No ideas in the test yet"
                body="A simple page where people can sign up and a few real conversations tell you more than a month of building."
                action={add}
              />
            )
          }
        </LoadedList>
        {list.hasMore ? (
          <div className="border-t border-border px-5 py-3 text-center">
            <Button variant="ghost" size="sm" loading={list.loadingMore} onClick={() => list.more()}>
              Show more
            </Button>
          </div>
        ) : null}
      </Section>
      {adding ? <NewIdea bid={bid} onClose={() => setAdding(false)} /> : null}
    </>
  );
}

function LogTalk({ bid, id, onClose }: { bid: string; id: string; onClose: () => void }) {
  const [who, setWho] = useState("");
  const [outcome, setOutcome] = useState("interested");
  const [note, setNote] = useState("");
  const log = useAction(
    () => api.post<Idea>(bpath(bid, `${CHECKS}/${id}/conversations`), { who: who.trim(), outcome, note: note.trim() }),
    {
      invalidate: touched(bid),
      success: (r) =>
        r.status === "passed" ? "Written down. That was the last one needed: people want it." : "Written down",
      onSuccess: onClose,
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Write down a conversation"
      subtitle="With someone who might really buy. A no is worth writing down too."
      submit="Save it"
      pending={log.isPending}
      disabled={!who.trim()}
      onSubmit={() => log.mutate()}
    >
      <Field label="Who did you speak to?">
        {(id2) => (
          <Input
            id={id2}
            maxLength={200}
            placeholder="Office manager at a design studio"
            value={who}
            onChange={(e) => setWho(e.target.value)}
          />
        )}
      </Field>
      <div>
        <p className="mb-1.5 text-[13px] font-medium text-foreground/80">How did it go?</p>
        <div className="max-w-full overflow-x-auto">
          <Segmented
            value={outcome}
            onChange={setOutcome}
            options={[
              { value: "interested", label: "Interested" },
              { value: "committed", label: "Said yes" },
              { value: "not_interested", label: "Not interested" },
            ]}
          />
        </div>
      </div>
      <Field label="What did they say?" hint="The words they used are often the best words for your page.">
        {(id2) => <Textarea id={id2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}

function LinkPage({ bid, id, onClose }: { bid: string; id: string; onClose: () => void }) {
  const [page, setPage] = useState("");
  const link = useAction(() => api.patch(bpath(bid, `${CHECKS}/${id}`), { landing_page_id: page }), {
    invalidate: touched(bid),
    success: "Linked. Its sign-ups count from now on.",
    onSuccess: onClose,
  });
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Link a sign-up page"
      submit="Link this page"
      pending={link.isPending}
      disabled={!page}
      onSubmit={() => link.mutate()}
    >
      <PagePicker bid={bid} value={page} onChange={setPage} />
    </FormSheet>
  );
}

export function IdeaPage({ bid, id }: { bid: string; id: string }) {
  const read = useApi<Idea>(bpath(bid, `${CHECKS}/${id}`));
  const pages = useList<LandingPage>(gpath(bid, "/landing-pages"));
  const [sheet, setSheet] = useState<"talk" | "page" | null>(null);
  const stop = useAction(() => api.patch(bpath(bid, `${CHECKS}/${id}`), { stop: true }), {
    invalidate: touched(bid),
    success: "The test is stopped",
  });
  if (read.error && !read.data) return <NotHere bid={bid} />;
  return (
    <Loaded query={read} rows={4}>
      {(i) => {
        const p = i.progress;
        const running = i.status === "running";
        const page = pages.rows?.find((x) => x.id === i.landing_page_id);
        const talk = (
          <Button
            variant="primary"
            icon={<MessageCircle className="size-4" aria-hidden />}
            onClick={() => setSheet("talk")}
          >
            Write down a conversation
          </Button>
        );
        return (
          <div>
            <Back bid={bid} tab="ideas">
              Test an idea
            </Back>
            <div className="mb-5 flex flex-wrap items-start justify-between gap-4">
              <div className="min-w-0">
                <h1 className="text-[28px] font-semibold leading-tight tracking-[-0.03em] break-words">{i.idea}</h1>
                <p className="mt-1 text-sm text-foreground/80 break-words">“{i.promise}”</p>
                <p className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                  <Pill word={ideaWord(i.status)} />
                  {leftText(i)}
                </p>
              </div>
              {running ? (
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="ghost"
                    loading={stop.isPending}
                    onClick={async () => {
                      const yes = await ask({
                        title: "Stop this test?",
                        body: "What you wrote down stays, but it can't be started again.",
                        confirmLabel: "Stop it",
                        destructive: true,
                      });
                      if (yes) stop.mutate();
                    }}
                  >
                    Stop the test
                  </Button>
                  {talk}
                </div>
              ) : null}
            </div>
            {i.status === "passed" ? (
              <Notice tone="good">
                <span className="font-medium">People want it.</span> Both targets were reached. Next, put it{" "}
                <Go to={areaPath(bid, "website", "sell")}>among what you sell</Go>.
              </Notice>
            ) : null}
            {i.status === "failed" ? (
              <Notice tone="warning">
                <span className="font-medium">Not enough interest in time.</span> Change the promise or who you ask, and{" "}
                <Go to={hubPath(bid, "ideas")}>test it again</Go> before building anything.
              </Notice>
            ) : null}
            <Stats>
              <Stat label="Sign-ups" value={`${formatNumber(p?.signups ?? 0)} of ${formatNumber(i.target_signups)}`} />
              <Stat
                label="Good conversations"
                value={`${formatNumber(p?.conversations ?? 0)} of ${formatNumber(i.target_conversations)}`}
                hint="Interested, or said yes"
              />
              <Stat label="Saw the page" value={i.landing_page_id ? formatNumber(p?.views ?? 0) : "—"} />
              <Stat label="Signed up after seeing it" value={formatPercent(p?.signup_rate, 0)} />
            </Stats>
            <Section
              title="The sign-up page"
              action={
                running ? (
                  <Button size="sm" onClick={() => setSheet("page")}>
                    {i.landing_page_id ? "Use another page" : "Link a page"}
                  </Button>
                ) : undefined
              }
            >
              {i.landing_page_id ? (
                <p className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="font-medium">{page?.title ?? "Linked"}</span>
                  {page && page.status !== "published" ? <Badge tone="warning">Not published yet</Badge> : null}
                  {page?.public_url && page.status === "published" ? (
                    <a
                      href={page.public_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-link underline-offset-4 hover:underline"
                    >
                      See it as a visitor
                      <ExternalLink className="size-3.5" aria-hidden />
                    </a>
                  ) : null}
                </p>
              ) : (
                <p className="text-sm text-foreground/80">
                  No page is linked, so sign-ups can't be counted and the test can't pass.
                </p>
              )}
            </Section>
            <Section title="Conversations" subtitle="Real ones, with people who might buy." flush>
              {i.conversations.length ? (
                <ul className="divide-y divide-border border-t border-border">
                  {[...i.conversations].reverse().map((c) => (
                    <li key={`${c.at}${c.who}`} className="px-5 py-3.5">
                      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
                        <p className="min-w-0 text-sm font-medium break-words">{c.who}</p>
                        <Pill word={outcomeWord(c.outcome)} />
                      </div>
                      {c.note ? <p className="mt-0.5 text-sm text-foreground/80 break-words">{c.note}</p> : null}
                      <p className="mt-0.5 text-[13px] text-muted-foreground">{formatDateTime(c.at)}</p>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState
                  title="None written down yet"
                  body="Ask three people who might buy: would you pay for this, and how much?"
                />
              )}
            </Section>
            {sheet === "talk" ? <LogTalk bid={bid} id={i.id} onClose={() => setSheet(null)} /> : null}
            {sheet === "page" ? <LinkPage bid={bid} id={i.id} onClose={() => setSheet(null)} /> : null}
          </div>
        );
      }}
    </Loaded>
  );
}
