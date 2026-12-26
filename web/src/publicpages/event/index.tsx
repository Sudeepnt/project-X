/** One event of a business: what, when and where, and a short form to sign up. No sign-in. */
import { CircleAlert, CircleCheck, CircleX } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Loaded } from "@/components/kit";
import { Button, Card, Field, Input } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { useParams } from "@/lib/nav";
import { useAction, useApi } from "@/lib/queries";

interface PublicEvent {
  from: string;
  title: string;
  kind: string;
  starts_at: string;
  timezone: string;
  place: string | null;
  state: string;
}

const MARK = {
  good: { icon: CircleCheck, className: "bg-[var(--good-soft)] text-good" },
  stopped: { icon: CircleX, className: "bg-fill-2 text-text-2" },
  problem: { icon: CircleAlert, className: "bg-[var(--critical-soft)] text-critical" },
};

function Message({ mood, title, children }: { mood: keyof typeof MARK; title: string; children?: ReactNode }) {
  const { icon: Icon, className } = MARK[mood];
  return (
    <div className="flex flex-col items-center px-6 py-10 text-center">
      <div className={`mb-5 flex size-14 items-center justify-center rounded-full ${className}`}>
        <Icon className="size-7" aria-hidden />
      </div>
      <h2 className="text-[20px] font-bold tracking-[-0.02em]">{title}</h2>
      {children ? <div className="mt-2 max-w-sm text-[15px] text-text-2">{children}</div> : null}
    </div>
  );
}

/** The time on the business's clock, with its name, so nobody in another place comes an hour late. */
function startsAt(e: PublicEvent): string {
  const words = (timeZone?: string) =>
    new Intl.DateTimeFormat(undefined, {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
      timeZoneName: "short",
      timeZone,
    }).format(new Date(e.starts_at));
  try {
    return words(e.timezone);
  } catch {
    return words();
  }
}

export function Page() {
  const { slug, event } = useParams({ strict: false }) as { slug: string; event: string };
  const path = `/api/v1/public/events/${encodeURIComponent(slug)}/${encodeURIComponent(event)}`;
  const q = useApi<PublicEvent>(path);
  const gone = q.error instanceof ApiError && q.error.status === 404;
  return (
    <main className="mx-auto flex min-h-screen w-full max-w-xl flex-col justify-center px-4 py-10">
      <Card className="overflow-hidden">
        {gone ? (
          <Message mood="problem" title="We can't find this event">
            The link may be incomplete. Ask whoever sent it to you for a new one.
          </Message>
        ) : (
          <Loaded query={q} rows={4}>
            {(e) => <Event path={path} e={e} />}
          </Loaded>
        )}
      </Card>
      <p className="mt-4 text-center text-[12.5px] text-muted">Made with {BRAND.name}</p>
    </main>
  );
}

function Event({ path, e }: { path: string; e: PublicEvent }) {
  const [f, setF] = useState({ name: "", email: "", consent: false });
  const [done, setDone] = useState(false);
  const join = useAction(() => api.post(path, { name: f.name.trim(), email: f.email.trim(), consent: f.consent }), {
    invalidate: [path],
    onSuccess: () => setDone(true),
  });
  const badMail = f.email.trim() !== "" && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.trim());
  return (
    <>
      <div className="px-6 pt-7 pb-6">
        <p className="text-[14px] font-medium text-muted">{e.from}</p>
        <h1 className="mt-1 text-[24px] font-bold leading-tight tracking-[-0.02em] break-words">{e.title}</h1>
        <p className="mt-3 text-[15px]">{startsAt(e)}</p>
        <p className="mt-0.5 text-[15px] break-words text-text-2">
          {e.kind === "in_person"
            ? (e.place ?? "We will tell you where by email.")
            : "Online. We email you the link to join."}
        </p>
      </div>
      <div className="border-t border-hairline">
        {done ? (
          <Message mood="good" title="You are signed up">
            We sent the details to {f.email.trim()}, and remind you the day before.
          </Message>
        ) : e.state === "over" ? (
          <Message mood="stopped" title="Sign-up is closed">
            This event has started or is over. Ask {e.from} about the next one.
          </Message>
        ) : e.state === "full" ? (
          <Message mood="stopped" title="Every place is taken">
            Ask {e.from} if one comes free.
          </Message>
        ) : (
          <form
            className="space-y-4 px-6 py-6"
            onSubmit={(ev) => {
              ev.preventDefault();
              join.mutate();
            }}
          >
            <Field label="Your name">
              {(id) => (
                <Input
                  id={id}
                  autoComplete="name"
                  maxLength={200}
                  value={f.name}
                  onChange={(x) => setF({ ...f, name: x.target.value })}
                />
              )}
            </Field>
            <Field label="Your email" error={badMail ? "This does not look like an email address." : null}>
              {(id) => (
                <Input
                  id={id}
                  type="email"
                  autoComplete="email"
                  maxLength={320}
                  value={f.email}
                  onChange={(x) => setF({ ...f, email: x.target.value })}
                />
              )}
            </Field>
            <label className="flex cursor-pointer items-start gap-3 text-[14px] text-text-2">
              <input
                type="checkbox"
                className="mt-0.5 size-4 shrink-0 accent-[var(--accent)]"
                checked={f.consent}
                onChange={(x) => setF({ ...f, consent: x.target.checked })}
              />
              <span>{e.from} may email me about this event.</span>
            </label>
            <Button
              type="submit"
              variant="primary"
              className="w-full justify-center"
              loading={join.isPending}
              disabled={!f.name.trim() || !f.email.trim() || badMail || !f.consent}
            >
              Sign up
            </Button>
          </form>
        )}
      </div>
    </>
  );
}
