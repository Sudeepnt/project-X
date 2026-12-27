/** Hours and calendars: when the business takes meetings, and the calendars it already uses elsewhere. */
import { CalendarSync, Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Loaded, Section, useParam } from "@/components/kit";
import { Button, EmptyState, Field, Input, Select, Switch } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { calendarPaths, Notice, Pill, useLater } from "./parts";
import { addDays, dayLabel } from "./time";
import type { Connection, Hours, Windows } from "./types";
import { connectProblem, PROVIDERS, providerLabel, WEEK_KEYS } from "./words";

/** A Monday, so the names of the days can be written in the reader's language. */
const A_MONDAY = "2024-01-01";
const dayWord = (i: number): string => dayLabel(addDays(A_MONDAY, i), { weekday: "long" });

export function SetupTab({ bid, canEdit, isOwner }: { bid: string; canEdit: boolean; isOwner: boolean }) {
  const hours = useApi<Hours>(bpath(bid, "/calendar/settings"));
  return (
    <>
      <Arrived />
      <Loaded query={hours}>{(h) => <HoursForm bid={bid} saved={h} canEdit={canEdit} />}</Loaded>
      <Calendars bid={bid} canEdit={canEdit} isOwner={isOwner} />
    </>
  );
}

/** Coming back from signing in at Google or Microsoft: say how it went, once, then tidy the address. */
function Arrived() {
  const [connected, setConnected] = useParam("connected");
  const [error, setError] = useParam("error");
  const [said] = useState<{ tone: "good" | "critical"; text: string } | null>(() =>
    connected
      ? { tone: "good", text: `${providerLabel(connected)} is connected. We read when you are busy every ten minutes.` }
      : error
        ? { tone: "critical", text: connectProblem(error) }
        : null,
  );
  const tidy = useRef(() => {});
  tidy.current = () => {
    if (connected) setConnected(null);
    else if (error) setError(null);
  };
  useEffect(() => {
    if (connected || error) tidy.current();
  }, [connected, error]);
  return said ? (
    <Notice tone={said.tone} className="mb-4">
      {said.text}
    </Notice>
  ) : null;
}

/* ------------------------------------------------------------------ working hours */

const same = (a: Hours, b: Hours): boolean => JSON.stringify(normal(a)) === JSON.stringify(normal(b));
const normal = (h: Hours) => ({
  w: WEEK_KEYS.map((k) => h.working_hours[k] ?? []),
  b: h.buffer_minutes,
  n: h.min_notice_minutes,
  s: h.slot_step_minutes,
  d: h.default_duration_minutes,
});

/** The first thing wrong with a day's times, in plain words. The server checks again. */
function dayProblem(windows: Windows): string | null {
  let last = "";
  for (const [from, to] of windows) {
    if (!from || !to) return "Fill in both times.";
    if (from >= to) return "Closing must be after opening.";
    if (from < last) return "The second set of hours must start after the first ends.";
    last = to;
  }
  return null;
}

function HoursForm({ bid, saved, canEdit }: { bid: string; saved: Hours; canEdit: boolean }) {
  const [h, setH] = useState<Hours>(saved);
  // What the server holds, as far as this form knows: the last answer to a save, or what was read.
  const [base, setBase] = useState<Hours>(saved);
  // Follow the server when someone else changes the hours, but never over our own typing after a save.
  const [seen, setSeen] = useState(saved);
  if (!same(seen, saved)) {
    setSeen(saved);
    if (!same(saved, base)) {
      setBase(saved);
      setH(saved);
    }
  }
  const save = useAction(
    () =>
      api.put<Hours>(bpath(bid, "/calendar/settings"), {
        // The whole week every time: a day left out would be saved as closed.
        working_hours: Object.fromEntries(WEEK_KEYS.map((k) => [k, h.working_hours[k] ?? []])),
        buffer_minutes: h.buffer_minutes,
        min_notice_minutes: h.min_notice_minutes,
        slot_step_minutes: h.slot_step_minutes,
        default_duration_minutes: h.default_duration_minutes,
      }),
    {
      invalidate: [bpath(bid, "/calendar")],
      success: "Hours saved",
      onSuccess: (r) => {
        setBase(r);
        setH(r);
      },
    },
  );
  const setDay = (key: string, windows: Windows) =>
    setH({ ...h, working_hours: { ...h.working_hours, [key]: windows } });
  const problems = WEEK_KEYS.map((k) => dayProblem(h.working_hours[k] ?? []));
  const numbersOk =
    inRange(h.buffer_minutes, 0, 240) &&
    inRange(h.min_notice_minutes, 0, 20160) &&
    inRange(h.default_duration_minutes, 5, 480);
  const changed = !same(h, base);
  const steps = [...new Set([15, 30, 60, h.slot_step_minutes])].sort((a, b) => a - b);

  return (
    <Section
      title="Working hours"
      subtitle="When you take meetings. Free times are only ever offered inside these hours."
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (changed && numbersOk && problems.every((p) => !p) && !save.isPending) save.mutate();
        }}
      >
        <ul className="divide-y divide-border">
          {WEEK_KEYS.map((key, i) => {
            const windows = h.working_hours[key] ?? [];
            const name = dayWord(i);
            return (
              <li key={key} className="flex flex-col gap-x-4 gap-y-2 py-2.5 sm:flex-row sm:items-start">
                <div className="flex shrink-0 items-center gap-3 sm:w-40 sm:pt-1.5">
                  <Switch
                    label={`Open on ${name}`}
                    checked={windows.length > 0}
                    disabled={!canEdit}
                    onCheckedChange={(on) => setDay(key, on ? [["09:00", "17:00"]] : [])}
                  />
                  <span className="text-sm font-medium">{name}</span>
                </div>
                <div className="min-w-0 flex-1 space-y-1.5">
                  {windows.length ? (
                    windows.map(([from, to], w) => (
                      // biome-ignore lint/suspicious/noArrayIndexKey: a day has one or two sets of hours, edited in place
                      <div key={w} className="flex flex-wrap items-center gap-2 text-sm">
                        <Input
                          type="time"
                          aria-label={w === 0 ? `${name} opens at` : `${name} opens again at`}
                          className="h-9 w-[7.5rem] px-2 sm:w-32 sm:px-3"
                          disabled={!canEdit}
                          value={from}
                          onChange={(e) =>
                            setDay(
                              key,
                              windows.map((x, j) => (j === w ? [e.target.value, x[1]] : x)),
                            )
                          }
                        />
                        <span className="text-muted-foreground">to</span>
                        <Input
                          type="time"
                          aria-label={w === 0 ? `${name} closes at` : `${name} closes again at`}
                          className="h-9 w-[7.5rem] px-2 sm:w-32 sm:px-3"
                          disabled={!canEdit}
                          value={to === "24:00" ? "23:59" : to}
                          onChange={(e) =>
                            setDay(
                              key,
                              windows.map((x, j) => (j === w ? [x[0], e.target.value] : x)),
                            )
                          }
                        />
                        {canEdit && w > 0 ? (
                          <Button
                            size="icon"
                            variant="ghost"
                            className="size-8"
                            aria-label={`Remove the second set of hours on ${name}`}
                            onClick={() =>
                              setDay(
                                key,
                                windows.filter((_, j) => j !== w),
                              )
                            }
                          >
                            <X className="size-4" aria-hidden />
                          </Button>
                        ) : null}
                        {canEdit && w === windows.length - 1 && windows.length < 3 ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            icon={<Plus className="size-3.5" aria-hidden />}
                            aria-label={`Add a break on ${name}`}
                            onClick={() => setDay(key, [...windows, ["", ""]])}
                          >
                            Add a break
                          </Button>
                        ) : null}
                      </div>
                    ))
                  ) : (
                    <p className="text-sm text-muted-foreground sm:pt-1.5">Closed</p>
                  )}
                  {problems[i] ? (
                    <p className="text-[13px] text-destructive" role="alert">
                      {problems[i]}
                    </p>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>

        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field
            label="Gap between meetings, in minutes"
            hint="Time kept free before and after each one."
            error={inRange(h.buffer_minutes, 0, 240) ? null : "From 0 to 240 minutes."}
          >
            {(id) => (
              <Whole
                id={id}
                value={h.buffer_minutes}
                disabled={!canEdit}
                onChange={(n) => setH({ ...h, buffer_minutes: n })}
              />
            )}
          </Field>
          <Field
            label="Shortest notice for a new meeting, in hours"
            hint="Nothing is offered sooner than this from now."
            error={inRange(h.min_notice_minutes, 0, 20160) ? null : "From 0 to 336 hours (two weeks)."}
          >
            {(id) => (
              <Whole
                id={id}
                value={h.min_notice_minutes / 60}
                disabled={!canEdit}
                onChange={(n) => setH({ ...h, min_notice_minutes: Math.round(n * 60) })}
              />
            )}
          </Field>
          <Field label="Meetings start" hint="On the hour, the half hour or the quarter.">
            {(id) => (
              <Select
                id={id}
                disabled={!canEdit}
                value={h.slot_step_minutes}
                onChange={(e) => setH({ ...h, slot_step_minutes: Number(e.target.value) })}
              >
                {steps.map((m) => (
                  <option key={m} value={m}>
                    {m === 60 ? "Every hour" : `Every ${m} minutes`}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field
            label="Usual meeting length, in minutes"
            hint="Used when a new event does not say how long it is."
            error={inRange(h.default_duration_minutes, 5, 480) ? null : "From 5 to 480 minutes."}
          >
            {(id) => (
              <Whole
                id={id}
                value={h.default_duration_minutes}
                disabled={!canEdit}
                onChange={(n) => setH({ ...h, default_duration_minutes: n })}
              />
            )}
          </Field>
        </div>
        {canEdit ? (
          <div className="mt-4 flex justify-end gap-2">
            {changed ? (
              <Button variant="ghost" onClick={() => setH(base)}>
                Undo my changes
              </Button>
            ) : null}
            <Button
              type="submit"
              variant="primary"
              loading={save.isPending}
              disabled={!changed || !numbersOk || problems.some((p) => !!p)}
            >
              Save hours
            </Button>
          </div>
        ) : null}
      </form>
    </Section>
  );
}

const inRange = (n: number, low: number, high: number): boolean => Number.isFinite(n) && n >= low && n <= high;

/** A whole number typed by hand; an empty box reads as zero. */
function Whole({
  id,
  value,
  onChange,
  disabled,
}: {
  id: string;
  value: number;
  onChange: (n: number) => void;
  disabled?: boolean;
}) {
  return (
    <Input
      id={id}
      inputMode="numeric"
      className="w-28 tabular"
      disabled={disabled}
      value={Number.isFinite(value) ? String(value) : ""}
      onChange={(e) => onChange(Number(e.target.value.replace(/[^\d]/g, "").slice(0, 5) || 0))}
    />
  );
}

/* ------------------------------------------------------------------ the calendars used elsewhere */

function Calendars({ bid, canEdit, isOwner }: { bid: string; canEdit: boolean; isOwner: boolean }) {
  const list = useApi<{ items: Connection[] }>(bpath(bid, "/calendar/connections"));
  const later = useLater(() => list.refetch());
  const [unavailable, setUnavailable] = useState<string | null>(null);
  const connect = useAction(
    async (provider: string) => {
      try {
        return await api.get<{ url: string }>(bpath(bid, `/calendar/connections/${provider}/start`));
      } catch (error) {
        // Not set up on this installation: say so calmly, in place, instead of a technical sentence.
        if (error instanceof ApiError && error.code === "not_configured") {
          setUnavailable(provider);
          return null;
        }
        throw error;
      }
    },
    {
      onSuccess: (r) => {
        if (r?.url) window.location.assign(r.url);
      },
    },
  );
  const copy = useAction(
    (v: { id: string; on: boolean }) =>
      api.patch<Connection>(bpath(bid, `/calendar/connections/${v.id}`), { push_events: v.on }),
    {
      invalidate: [bpath(bid, "/calendar/connections")],
      success: (c) =>
        c.push_events ? "Your events are copied there from now on" : "Your events are no longer copied there",
    },
  );
  const check = useAction(
    (id: string) => api.post<{ queued: boolean }>(bpath(bid, `/calendar/connections/${id}/sync`)),
    {
      success: "Checking now. This takes a few seconds.",
      onSuccess: later,
    },
  );
  const remove = useAction((id: string) => api.delete<void>(bpath(bid, `/calendar/connections/${id}`)), {
    invalidate: calendarPaths(bid),
    success: "Calendar disconnected",
  });
  const [asking, setAsking] = useState<string | null>(null);

  const buttons = (
    <div className="flex flex-wrap gap-2">
      {PROVIDERS.map((p) => (
        <Button
          key={p.key}
          loading={connect.isPending && connect.variables === p.key}
          onClick={() => {
            setUnavailable(null);
            connect.mutate(p.key);
          }}
        >
          Connect {p.label}
        </Button>
      ))}
    </div>
  );
  return (
    <Section
      title="Your other calendars"
      subtitle="Connect the calendar you already use, so nothing is booked over your day. We only read when you are busy, never what a meeting is about."
    >
      <Loaded query={list} rows={1}>
        {(data) => (
          <>
            {data.items.length ? (
              <ul className="mb-4 divide-y divide-border">
                {data.items.map((c) => {
                  const broken = c.status !== "connected";
                  return (
                    <li key={c.id} className="space-y-2 py-3">
                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                        <span className="text-sm font-medium">{providerLabel(c.provider)}</span>
                        <span className="min-w-0 truncate text-sm text-foreground/80">{c.label}</span>
                        <Pill
                          word={
                            broken
                              ? { label: "Stopped working", tone: "critical" }
                              : { label: "Connected", tone: "good" }
                          }
                        />
                      </div>
                      {broken ? (
                        <p className="text-sm text-destructive">
                          {c.last_error ?? "This calendar can no longer be read."} Connect it again to carry on.
                        </p>
                      ) : (
                        <p className="text-[13px] text-muted-foreground">
                          {c.last_synced_at ? `Last checked ${timeAgo(c.last_synced_at)}.` : "Not checked yet."}
                        </p>
                      )}
                      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                        <span className="flex items-center gap-2 text-sm">
                          <Switch
                            label={`Also put our events on ${c.label || providerLabel(c.provider)}`}
                            checked={c.push_events}
                            disabled={!isOwner || copy.isPending}
                            onCheckedChange={(on) => copy.mutate({ id: c.id, on })}
                          />
                          <span>Also put our events on this calendar</span>
                        </span>
                        {canEdit ? (
                          <Button
                            size="sm"
                            loading={check.isPending && check.variables === c.id}
                            onClick={() => check.mutate(c.id)}
                          >
                            Check now
                          </Button>
                        ) : null}
                        {isOwner && broken ? (
                          <Button size="sm" variant="primary" onClick={() => connect.mutate(c.provider)}>
                            Connect again
                          </Button>
                        ) : null}
                        {isOwner ? (
                          <Button size="sm" variant="ghost" onClick={() => setAsking(c.id)}>
                            Disconnect
                          </Button>
                        ) : null}
                      </div>
                      {asking === c.id ? (
                        <Notice tone="warning">
                          <p className="font-medium">Disconnect this calendar?</p>
                          <p className="mt-0.5">
                            We stop reading when you are busy there, so a meeting could be booked over something in it.
                          </p>
                          <div className="mt-2 flex flex-wrap gap-2">
                            <Button
                              size="sm"
                              variant="danger"
                              loading={remove.isPending}
                              onClick={() => remove.mutate(c.id, { onSuccess: () => setAsking(null) })}
                            >
                              Yes, disconnect it
                            </Button>
                            <Button size="sm" onClick={() => setAsking(null)}>
                              Keep it
                            </Button>
                          </div>
                        </Notice>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <EmptyState
                icon={<CalendarSync className="size-5" aria-hidden />}
                title="No calendar connected"
                body="Connect the one you already use so we never book over your day."
                action={isOwner ? buttons : undefined}
              />
            )}
            {data.items.length && isOwner ? buttons : null}
            {!isOwner ? (
              <p className="text-center text-[13px] text-muted-foreground">Only the owner can connect a calendar.</p>
            ) : null}
            {unavailable ? (
              <Notice className="mt-3">
                Connecting {providerLabel(unavailable)} is not available yet. Your events and reminders work without it.
              </Notice>
            ) : null}
          </>
        )}
      </Loaded>
    </Section>
  );
}
