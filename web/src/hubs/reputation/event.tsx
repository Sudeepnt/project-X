/** One event: its sign-up page, who is coming, and afterwards who came. */
import { useEffect, useState } from "react";
import { DataTable, Facts, FormSheet, Loaded, Section } from "@/components/kit";
import { Button, EmptyState, Field, Input } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/format";
import { gpath, useAction, useApi } from "@/lib/queries";
import { looksWeb, touched, webAddress } from "./data";
import { type EventDraft, EventFields, emptyEvent, eventProblem, forBox, instant } from "./event-fields";
import { personPath } from "./links";
import { Back, CopyButton, Go, Note, Out, Pill, RecordHead, useGo } from "./parts";
import type { EventDetail, Guest } from "./types";
import { eventKind } from "./words";

/** Only while nobody has signed up: after that people count on it. */
function Remove({ bid, e }: { bid: string; e: EventDetail }) {
  const go = useGo();
  const remove = useAction(() => api.delete(gpath(bid, `/events/${e.id}`)), {
    invalidate: touched(bid),
    success: "Event removed",
    onSuccess: () => go(`/b/${bid}/reputation?tab=shows`),
  });
  return (
    <Button
      variant="ghost"
      loading={remove.isPending}
      onClick={async () =>
        (await ask({
          title: `Remove ${e.title}?`,
          body: "Its sign-up page closes. Nobody has signed up yet, so nobody needs telling.",
          confirmLabel: "Remove it",
          destructive: true,
        })) && remove.mutate()
      }
    >
      Remove
    </Button>
  );
}

export function EventPage({ bid, id }: { bid: string; id: string }) {
  const one = useApi<EventDetail>(gpath(bid, `/events/${id}`));
  const [editing, setEditing] = useState(false);
  const [counting, setCounting] = useState(false);
  const starts = one.data?.starts_at;
  const [, again] = useState(0);
  // A page left open changes by itself at the moment the event begins (timers longer than a day are not needed).
  useEffect(() => {
    const left = starts ? new Date(starts).getTime() - Date.now() : 0;
    if (left <= 0 || left > 864e5) return;
    const t = setTimeout(() => again((n) => n + 1), left + 500);
    return () => clearTimeout(t);
  }, [starts]);
  return (
    <div>
      <Back bid={bid} tab="shows">
        Podcast and events
      </Back>
      <Loaded query={one}>
        {(e) => {
          const open = e.status === "open";
          const started = new Date(e.starts_at).getTime() <= Date.now();
          return (
            <>
              <RecordHead
                title={e.title}
                under={
                  <>
                    <span>{eventKind(e.kind)}</span>
                    <span>{formatDateTime(e.starts_at)}</span>
                    {open ? null : <Pill word={{ label: "Over", tone: "neutral" }} />}
                  </>
                }
                actions={
                  <>
                    {e.registered === 0 ? <Remove bid={bid} e={e} /> : null}
                    {open ? <Button onClick={() => setEditing(true)}>Change details</Button> : null}
                    {started ? (
                      <Button variant={open ? "primary" : "secondary"} onClick={() => setCounting(true)}>
                        {open ? "Say who came" : "Correct who came"}
                      </Button>
                    ) : null}
                  </>
                }
              />
              {open && started ? (
                <Note tone="warning" className="mb-5">
                  This event has started or is over. Say who came, and send the recording to those who could not.
                </Note>
              ) : null}
              <div className="grid items-start gap-x-5 lg:grid-cols-2">
                <Section title="The event">
                  <Facts
                    rows={[
                      ["Starts", formatDateTime(e.starts_at)],
                      [
                        e.kind === "in_person" ? "Address" : "Link to join",
                        !e.where ? (
                          "Not filled in yet"
                        ) : looksWeb(e.where) ? (
                          <Out key="w" href={e.where}>
                            {e.where}
                          </Out>
                        ) : (
                          e.where
                        ),
                      ],
                      ["Places", e.capacity ? formatNumber(e.capacity) : "No limit"],
                      ["Signed up", formatNumber(e.registered)],
                      ["Came", open ? null : formatNumber(e.attended)],
                      [
                        "Recording",
                        e.recording_url ? (
                          <Out key="r" href={e.recording_url}>
                            Open the recording
                          </Out>
                        ) : null,
                      ],
                    ]}
                  />
                </Section>
                {open && !started ? (
                  <Section title="Sign-up page" subtitle="Share this link in a post, an email or a message.">
                    <p className="text-[13px] break-all text-foreground/80">{e.signup_url}</p>
                    <div className="mt-3 flex flex-wrap items-center gap-3">
                      <CopyButton primary text={e.signup_url} label="Copy the link" done="Copied" />
                      <Out href={e.signup_url}>See the page</Out>
                    </div>
                  </Section>
                ) : null}
              </div>
              <Section title="Who signed up" flush>
                <DataTable<Guest>
                  label="People who signed up"
                  rows={e.guests}
                  rowKey={(g) => g.contact_id}
                  empty={
                    <EmptyState
                      title="Nobody yet"
                      body={open ? "People show here as soon as they sign up." : "No one signed up for this one."}
                    />
                  }
                  columns={[
                    {
                      header: "Name",
                      cell: (g) => <Go to={personPath(bid, g.contact_id)}>{g.name || g.email || "No name"}</Go>,
                    },
                    { header: "Email", cell: (g) => <span className="break-all">{g.email ?? "None"}</span> },
                    { header: "Came", cell: (g) => (open ? "Not yet known" : g.attended ? "Yes" : "No") },
                  ]}
                />
              </Section>
              <Change bid={bid} e={e} open={editing} onClose={() => setEditing(false)} />
              <WhoCame bid={bid} e={e} open={counting} onClose={() => setCounting(false)} />
            </>
          );
        }}
      </Loaded>
    </div>
  );
}

function Change({ bid, e, open, onClose }: { bid: string; e: EventDetail; open: boolean; onClose: () => void }) {
  const [f, setF] = useState<EventDraft>(emptyEvent);
  const was = forBox(e.starts_at);
  // biome-ignore lint/correctness/useExhaustiveDependencies: a refresh behind the open form must not undo typing
  useEffect(() => {
    if (open)
      setF({
        title: e.title,
        kind: e.kind,
        at: was,
        where: e.where ?? "",
        seats: e.capacity ? String(e.capacity) : "",
      });
  }, [open]);
  const keep = useAction(
    () =>
      api.patch(gpath(bid, `/events/${e.id}`), {
        title: f.title.trim(),
        ...(f.at === was ? {} : { starts_at: instant(f.at) }),
        join_url: f.where.trim(),
        capacity: f.seats ? Number(f.seats) : null,
      }),
    { invalidate: touched(bid), success: "Saved", onSuccess: onClose },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Change details"
      submit="Save changes"
      pending={keep.isPending}
      disabled={!!eventProblem(f, was)}
      onSubmit={() => keep.mutate()}
    >
      {e.registered > 0 ? (
        <Note>
          People who already signed up see the change in the reminder we send the day before. If it is a big one, tell
          them yourself too.
        </Note>
      ) : null}
      <EventFields value={f} onChange={setF} fixedKind wasAt={was} />
    </FormSheet>
  );
}

function WhoCame({ bid, e, open, onClose }: { bid: string; e: EventDetail; open: boolean; onClose: () => void }) {
  const [came, setCame] = useState<Set<string>>(new Set());
  const [recording, setRecording] = useState("");
  // biome-ignore lint/correctness/useExhaustiveDependencies: a refresh behind the open form must not undo ticks
  useEffect(() => {
    if (!open) return;
    setCame(new Set(e.guests.filter((g) => g.attended && g.email).map((g) => g.email as string)));
    setRecording(e.recording_url ?? "");
  }, [open]);
  const people = e.guests.filter((g) => g.email);
  const bad = recording.trim() !== "" && !looksWeb(webAddress(recording));
  const link = webAddress(recording);
  const fresh = !!link && link !== (e.recording_url ?? "");
  const missed = people.length - came.size;
  const done = useAction(
    () =>
      api.post<{ attended: number; missed: number }>(gpath(bid, `/events/${e.id}/attendance`), {
        attended_emails: [...came],
        recording_url: link || null,
      }),
    {
      invalidate: touched(bid),
      success: (r) => `Saved: ${formatNumber(r.attended)} came, ${formatNumber(r.missed)} did not.`,
      onSuccess: onClose,
    },
  );
  const submit = async () => {
    if (fresh && missed > 0) {
      const yes = await ask({
        title:
          missed === 1 ? "Email the recording to 1 person?" : `Email the recording to ${formatNumber(missed)} people?`,
        body: "Everyone who signed up but did not come gets an email with the link, right away.",
        confirmLabel: "Save and send",
      });
      if (!yes) return;
    }
    done.mutate();
  };
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Who came"
      subtitle={e.status === "open" ? "Saving this closes the event." : undefined}
      submit="Save"
      pending={done.isPending}
      disabled={bad}
      onSubmit={submit}
    >
      {people.length ? (
        <fieldset>
          <legend className="mb-2 text-[13px] font-medium text-foreground/80">Tick everyone who came</legend>
          <div className="mb-2 flex gap-2">
            <Button size="sm" variant="ghost" onClick={() => setCame(new Set(people.map((g) => g.email as string)))}>
              Everyone
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setCame(new Set())}>
              Nobody
            </Button>
          </div>
          <ul className="divide-y divide-border overflow-hidden rounded-xl ring-1 ring-border">
            {people.map((g) => {
              const mail = g.email as string;
              return (
                <li key={g.contact_id}>
                  <label className="flex cursor-pointer items-center gap-3 px-3.5 py-2.5 text-sm hover:bg-muted">
                    <input
                      type="checkbox"
                      className="size-4 accent-primary"
                      checked={came.has(mail)}
                      onChange={(ev) => {
                        const next = new Set(came);
                        if (ev.target.checked) next.add(mail);
                        else next.delete(mail);
                        setCame(next);
                      }}
                    />
                    <span className="min-w-0">
                      <span className="block truncate font-medium">{g.name || mail}</span>
                      {g.name ? <span className="block truncate text-xs text-muted-foreground">{mail}</span> : null}
                    </span>
                  </label>
                </li>
              );
            })}
          </ul>
        </fieldset>
      ) : (
        <p className="text-sm text-foreground/80">Nobody signed up, so there is nothing to tick.</p>
      )}
      <Field
        label="Link to the recording"
        hint="If you have one. It is emailed at once to everyone who signed up but did not come."
        error={bad ? "This does not look like a web address." : null}
      >
        {(id) => <Input id={id} maxLength={480} value={recording} onChange={(ev) => setRecording(ev.target.value)} />}
      </Field>
    </FormSheet>
  );
}
