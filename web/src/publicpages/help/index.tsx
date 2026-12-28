/** The help page of a business, as its customers see it: find an answer, or ask. */
import { ChevronDown, Search } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Loaded } from "@/components/kit";
import { Message, PublicFrame } from "@/components/public";
import { Button, Card, Field, Input, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { formatNumber } from "@/lib/format";
import { useParams } from "@/lib/nav";
import { useAction, useApi } from "@/lib/queries";

interface HelpPage {
  business: string;
  welcome: string;
  articles: { id: string; title: string; body: string }[];
  reply_within_hours: number;
  form: { ts: number; token: string };
}

export function Page() {
  const { slug } = useParams({ strict: false }) as { slug: string };
  const path = `/api/v1/public/help/${encodeURIComponent(slug)}`;
  const page = useApi<HelpPage>(path);
  if (page.error instanceof ApiError && page.error.status === 404)
    return (
      <PublicFrame note={`Made with ${BRAND.name}`}>
        <Message mood="stopped" title="This page isn't open">
          The address may be wrong, or the business has closed its help page.
        </Message>
      </PublicFrame>
    );
  return (
    <PublicFrame note={`Made with ${BRAND.name}`} wide top bare>
      <Loaded query={page}>{(p) => <Help p={p} path={path} />}</Loaded>
    </PublicFrame>
  );
}

const norm = (s: string) => s.toLowerCase();
/** Every word typed must be somewhere in the article; a word in its title brings it up. */
export function matching(articles: HelpPage["articles"], typed: string): HelpPage["articles"] {
  const words = norm(typed).split(/\s+/).filter(Boolean);
  if (!words.length) return articles;
  return articles
    .filter((a) => words.every((w) => norm(`${a.title} ${a.body}`).includes(w)))
    .sort(
      (a, b) =>
        Number(words.some((w) => norm(b.title).includes(w))) - Number(words.some((w) => norm(a.title).includes(w))),
    );
}

function Help({ p, path }: { p: HelpPage; path: string }) {
  const [typed, setTyped] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const found = matching(p.articles, typed);
  return (
    <div className="animate-in">
      <header className="mb-7 text-center">
        <p className="text-sm font-medium text-foreground/80">{p.business}</p>
        <h1 className="mt-1.5 font-display text-[30px] leading-tight font-semibold tracking-[-0.02em] whitespace-pre-wrap sm:text-[34px]">
          {p.welcome || "How can we help?"}
        </h1>
        {p.articles.length ? (
          <div className="relative mx-auto mt-6 max-w-lg text-start">
            <Search
              aria-hidden
              className="pointer-events-none absolute start-3.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
            />
            <Input
              type="search"
              className="h-11 bg-card ps-10"
              aria-label="Search for an answer"
              placeholder="Search for an answer"
              value={typed}
              onChange={(e) => {
                setTyped(e.target.value);
                setOpen(null);
              }}
            />
          </div>
        ) : null}
      </header>
      {p.articles.length ? (
        <Card className="mb-5 overflow-hidden rounded-2xl">
          {found.length ? (
            <ul className="divide-y divide-border">
              {found.map((a) => (
                <li key={a.id}>
                  <h2>
                    <button
                      type="button"
                      aria-expanded={open === a.id}
                      aria-controls={`a-${a.id}`}
                      onClick={() => setOpen(open === a.id ? null : a.id)}
                      className="flex min-h-14 w-full items-center justify-between gap-4 px-5 py-3.5 text-start text-[15px] font-medium hover:bg-muted/60"
                    >
                      {a.title}
                      <ChevronDown
                        aria-hidden
                        className={`size-4 shrink-0 text-muted-foreground transition-transform ${open === a.id ? "rotate-180" : ""}`}
                      />
                    </button>
                  </h2>
                  <div id={`a-${a.id}`} hidden={open !== a.id} className="px-5 pb-5">
                    <p
                      dir="auto"
                      className="text-sm leading-relaxed break-words whitespace-pre-wrap text-foreground/85"
                    >
                      {a.body}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-5 py-8 text-center text-sm text-foreground/80" role="status">
              Nothing here about that. Ask us below and we'll answer you.
            </p>
          )}
        </Card>
      ) : null}
      <AskForm p={p} path={path} started={typed} />
    </div>
  );
}

const promised = (hours: number) =>
  hours < 24
    ? `within ${formatNumber(hours)} ${hours === 1 ? "hour" : "hours"}`
    : `within ${formatNumber(Math.ceil(hours / 24))} ${hours <= 24 ? "day" : "days"}`;

function AskForm({ p, path, started }: { p: HelpPage; path: string; started: string }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [subject, setSubject] = useState("");
  const [text, setText] = useState("");
  const [website, setWebsite] = useState("");
  const send = useAction(() =>
    api.post<{ number: number | null }>(`${path}/ask`, {
      name: name.trim(),
      email: email.trim(),
      subject: subject.trim(),
      text: text.trim(),
      website,
      ...p.form,
    }),
  );
  if (send.data)
    return (
      <Card className="overflow-hidden rounded-2xl">
        <Message mood="good" title="We have your question">
          We answer {promised(p.reply_within_hours)}, by email to {email.trim()}. The email we've just sent you has a
          link to your question, so you can read the answer there and write back.
        </Message>
      </Card>
    );
  return (
    <Card className="rounded-2xl p-5 sm:p-7">
      <h2 className="text-lg font-semibold tracking-[-0.01em]">
        {p.articles.length ? "Didn't find it? Ask us" : "Ask us"}
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">We answer {promised(p.reply_within_hours)}, by email.</p>
      <form
        className="mt-5 space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          send.mutate();
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Your name">
            {(id) => (
              <Input
                id={id}
                autoComplete="name"
                required
                maxLength={120}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            )}
          </Field>
          <Field label="Your email">
            {(id) => (
              <Input
                id={id}
                type="email"
                autoComplete="email"
                required
                maxLength={320}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            )}
          </Field>
        </div>
        <Field label="In a few words">
          {(id) => (
            <Input
              id={id}
              required
              maxLength={200}
              placeholder={started.trim() || undefined}
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
            />
          )}
        </Field>
        <Field label="Your question">
          {(id) => (
            <Textarea
              id={id}
              className="min-h-32"
              required
              maxLength={5000}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          )}
        </Field>
        {/* Nobody sees this field; programs that fill in every form do. */}
        <div aria-hidden className="absolute -left-[9999px] h-0 overflow-hidden">
          <label>
            Leave this empty
            <input tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} />
          </label>
        </div>
        <Button type="submit" variant="primary" className="w-full sm:w-auto" loading={send.isPending}>
          Send your question
        </Button>
      </form>
    </Card>
  );
}
