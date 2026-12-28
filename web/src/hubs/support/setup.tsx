/** Set-up: the public help page, what you promise, how answers end, and who gives them. */
import { Copy, ExternalLink } from "lucide-react";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";
import { Loaded, Section } from "@/components/kit";
import { TEAM } from "@/components/review";
import { Button, Field, Input, Select, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { mailPath, tabPath, websitePath } from "./links";
import { useMembers } from "./questions";
import type { Setup } from "./types";
import { RULE, useMay } from "./who";
import { Go, Note, PRIORITIES, refresh } from "./words";

export function SetupTab({ bid }: { bid: string }) {
  const setup = useApi<Setup>(bpath(bid, "/ops/support/setup"));
  const may = useMay(bid, "admin");
  return (
    <Loaded query={setup}>
      {(s) => (
        <>
          {may ? null : <Note className="mb-4">Only the owner or an admin can change these.</Note>}
          <div className="grid items-start gap-x-4 lg:grid-cols-2">
            <div className="min-w-0">
              <HelpPage bid={bid} s={s} may={may} />
              <HowTheyReach bid={bid} s={s} />
            </div>
            <div className="min-w-0">
              <Who bid={bid} s={s} may={may} />
              <Promises bid={bid} s={s} may={may} />
              <SignOff bid={bid} s={s} may={may} />
            </div>
          </div>
        </>
      )}
    </Loaded>
  );
}

const useSave = (bid: string, success: string) =>
  useAction((body: Partial<Setup>) => api.patch<Setup>(bpath(bid, "/ops/support/setup"), body), {
    invalidate: refresh(bid, "/ops/support", "/ops/tickets"),
    success,
  });

type P = { bid: string; s: Setup; may: boolean };

function HelpPage({ bid, s, may }: P) {
  const save = useSave(bid, "Saved");
  const [welcome, setWelcome] = useState(s.welcome);
  const copy = async () => {
    await navigator.clipboard.writeText(s.help_page_url);
    toast.success("Copied");
  };
  return (
    <Section
      title="Your help page"
      subtitle="Your help articles, and a form to ask you."
      action={
        <Switch
          checked={s.help_page}
          disabled={!may || save.isPending}
          onCheckedChange={(on) => save.mutate({ help_page: on })}
          label="Help page open to everyone"
        />
      }
    >
      {s.help_page ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2 rounded-xl bg-muted p-2 ps-3.5">
            <span className="min-w-0 flex-1 truncate text-sm">{s.help_page_url.replace(/^https?:\/\//, "")}</span>
            <Button size="sm" icon={<Copy className="size-3.5" />} onClick={copy}>
              Copy
            </Button>
            <Button
              size="sm"
              icon={<ExternalLink className="size-3.5" />}
              onClick={() => window.open(s.help_page_url, "_blank", "noopener")}
            >
              Open
            </Button>
          </div>
          <form
            className="space-y-3"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              save.mutate({ welcome: welcome.trim() });
            }}
          >
            <Field label="Words at the top" hint="Optional.">
              {(id) => (
                <Textarea
                  id={id}
                  className="min-h-16"
                  maxLength={300}
                  disabled={!may}
                  placeholder="How can we help?"
                  value={welcome}
                  onChange={(e) => setWelcome(e.target.value)}
                />
              )}
            </Field>
            {may && welcome.trim() !== s.welcome ? (
              <Button type="submit" size="sm" variant="primary" loading={save.isPending}>
                Save
              </Button>
            ) : null}
          </form>
          <p className="text-[13px] text-muted-foreground">
            {s.published_articles
              ? `${formatNumber(s.published_articles)} published ${s.published_articles === 1 ? "article is" : "articles are"} on it.`
              : "No article is published yet, so it only shows the form."}{" "}
            <Go to={tabPath(bid, "articles")}>See your articles</Go>
          </p>
        </div>
      ) : (
        <p className="text-sm text-foreground/80">
          It is closed. Open it, and put the address in your emails, on your website or in your profile.
        </p>
      )}
    </Section>
  );
}

function HowTheyReach({ bid, s }: { bid: string; s: Setup }) {
  const rows = [
    {
      title: "Email",
      on: !!s.mailbox,
      words: s.mailbox
        ? `Mail to ${s.mailbox} is read and sorted.`
        : "Connect your mailbox and questions come in by themselves.",
      to: mailPath(bid),
      go: s.mailbox ? "Your mail" : "Connect it",
    },
    {
      title: "Your website",
      on: true,
      words: "What people write in its contact form comes here.",
      to: websitePath(bid),
      go: "Your website",
    },
    {
      title: "Your help page",
      on: s.help_page,
      words: s.help_page ? "Open to everyone." : "Closed for now.",
      to: null,
      go: "",
    },
  ];
  return (
    <Section title="How questions reach you">
      <ul className="divide-y divide-border">
        {rows.map((r) => (
          <li key={r.title} className="flex items-start gap-3 py-3 first:pt-0 last:pb-0">
            <span
              aria-hidden
              className={`mt-1.5 size-2 shrink-0 rounded-full ${r.on ? "bg-success" : "bg-muted-foreground/40"}`}
            />
            <div className="min-w-0 flex-1 text-sm">
              <p className="font-medium">{r.title}</p>
              <p className="text-[13px] break-words text-muted-foreground">{r.words}</p>
            </div>
            {r.to ? (
              <Go to={r.to} className="shrink-0 text-[13px]">
                {r.go}
              </Go>
            ) : null}
          </li>
        ))}
      </ul>
    </Section>
  );
}

function Who({ bid, s, may }: P) {
  const members = useMembers(bid).filter((m) => m.role !== "viewer");
  const save = useAction(
    (to: string) =>
      to === "founder"
        ? api.delete(bpath(bid, `/help/rules/${RULE}`))
        : api.put(bpath(bid, "/help/rules"), {
            scope: RULE,
            to: to === "projectx" ? to : "team",
            assignee_id: to === "projectx" ? null : to,
          }),
    { invalidate: refresh(bid, "/ops/support", "/help"), success: "Saved. It counts from the next question on." },
  );
  return (
    <Section title="Who answers" subtitle="When a question needs a person, who gets it first?">
      <Select
        aria-label="Who answers"
        disabled={!may || save.isPending}
        value={s.who.assignee_id ?? s.who.to}
        onChange={(e) => save.mutate(e.target.value)}
      >
        <option value="founder">Me, or whoever picks it up</option>
        {members.map((m) => (
          <option key={m.user_id} value={m.user_id}>
            {m.name}
          </option>
        ))}
        <option value="projectx">{TEAM}</option>
      </Select>
      <p className="mt-2 text-[13px] text-muted-foreground">
        {s.who.to === "projectx" ? (
          <>
            Each one they finish counts as one of the <Go to={`/b/${bid}/help`}>checks in your plan</Go>, then comes out
            of your help balance.
          </>
        ) : (
          "Your AI drafts an answer first when one of your help articles covers it. Nothing goes out without a yes."
        )}
      </p>
    </Section>
  );
}

function Promises({ bid, s, may }: P) {
  const save = useSave(bid, "Saved. It counts for the questions that wait now, too.");
  const [hours, setHours] = useState<Record<string, string>>(
    Object.fromEntries(Object.entries(s.reply_hours).map(([k, v]) => [k, String(v)])),
  );
  const [days, setDays] = useState(String(s.close_after_days));
  const whole = (v: string | undefined, least: number, most: number) => {
    const n = Number(v);
    return v !== "" && Number.isInteger(n) && n >= least && n <= most ? n : null;
  };
  const next = Object.fromEntries(Object.entries(hours).map(([k, v]) => [k, whole(v, 1, 720)]));
  const quiet = whole(days, 0, 90);
  const ok = quiet !== null && Object.values(next).every((v) => v !== null);
  const changed = quiet !== s.close_after_days || Object.entries(s.reply_hours).some(([k, v]) => next[k] !== v);
  return (
    <Section
      title="What you promise"
      subtitle="How soon each kind of question gets an answer. You are told an hour before one runs out."
    >
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          if (ok) save.mutate({ reply_hours: next as unknown as Setup["reply_hours"], close_after_days: quiet });
        }}
      >
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {PRIORITIES.map((p) => (
            <Field key={p.key} label={p.label} hint="hours">
              {(id) => (
                <Input
                  id={id}
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={720}
                  required
                  disabled={!may}
                  value={hours[p.key] ?? ""}
                  onChange={(e) => setHours({ ...hours, [p.key]: e.target.value })}
                />
              )}
            </Field>
          ))}
        </div>
        <Field
          label="Close a question after this many quiet days"
          hint="Counted from your last answer. 0 means never. If they write again, it opens again."
        >
          {(id) => (
            <Input
              id={id}
              type="number"
              inputMode="numeric"
              min={0}
              max={90}
              required
              className="w-28"
              disabled={!may}
              value={days}
              onChange={(e) => setDays(e.target.value)}
            />
          )}
        </Field>
        {may && changed ? (
          <Button type="submit" size="sm" variant="primary" disabled={!ok} loading={save.isPending}>
            Save
          </Button>
        ) : null}
      </form>
    </Section>
  );
}

function SignOff({ bid, s, may }: P) {
  const save = useSave(bid, "Saved");
  const [words, setWords] = useState(s.sign_off);
  return (
    <Section title="How your answers end">
      <form
        className="space-y-3"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate({ sign_off: words.trim() });
        }}
      >
        <Field label="Last lines of every answer" hint="Optional. Your name, your phone number, your opening hours.">
          {(id) => (
            <Textarea
              id={id}
              className="min-h-16"
              maxLength={300}
              disabled={!may}
              value={words}
              onChange={(e) => setWords(e.target.value)}
            />
          )}
        </Field>
        {may && words.trim() !== s.sign_off ? (
          <Button type="submit" size="sm" variant="primary" loading={save.isPending}>
            Save
          </Button>
        ) : null}
      </form>
    </Section>
  );
}
