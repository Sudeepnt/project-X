/** When it may speak up on its own. */
import { type FormEvent, useState } from "react";
import { Loaded, Section } from "@/components/kit";
import { Button, Field, Input, Switch } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import { Go, hubPath, Notice, paths } from "./parts";
import type { AssistantSettings } from "./types";

/** The server's names for the days, each with a date that falls on it, so the reader's language names it. */
const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].map((id, i) => ({
  id,
  date: `2024-01-0${i + 1}T12:00:00Z`,
}));

export function useSettings(bid: string) {
  const path = paths(bid).settings;
  const query = useApi<AssistantSettings>(path);
  return { query, path };
}

export function SettingsTab({ bid }: { bid: string }) {
  const { query } = useSettings(bid);
  return (
    <Loaded query={query}>
      {(s) => <SettingsForm key={JSON.stringify({ ...s, enabled: undefined })} bid={bid} now={s} />}
    </Loaded>
  );
}

function SettingsForm({ bid, now }: { bid: string; now: AssistantSettings }) {
  const p = paths(bid);
  const [f, setF] = useState({ ...now, max_nudges_per_day: String(now.max_nudges_per_day) });
  const put = (body: Partial<AssistantSettings>) => api.put<AssistantSettings>(p.settings, body);
  const refresh = [p.settings, p.wakeups];
  const flip = useAction((enabled: boolean) => put({ enabled }), {
    invalidate: refresh,
    success: (s) => (s.enabled ? "It will speak up when something matters" : "It will only answer when you ask"),
  });
  const nudges = f.max_nudges_per_day.trim() === "" ? Number.NaN : Number(f.max_nudges_per_day);
  const badNudges = !Number.isInteger(nudges) || nudges < 0 || nudges > 30;
  // Only what changed is sent.
  const changes: Partial<AssistantSettings> = {};
  if (f.brief_time !== now.brief_time) changes.brief_time = f.brief_time;
  if (f.quiet_start !== now.quiet_start) changes.quiet_start = f.quiet_start;
  if (f.quiet_end !== now.quiet_end) changes.quiet_end = f.quiet_end;
  if (f.brief_days.join() !== now.brief_days.join()) changes.brief_days = f.brief_days;
  if (nudges !== now.max_nudges_per_day && !badNudges) changes.max_nudges_per_day = nudges;
  const save = useAction(() => put(changes), { invalidate: refresh, success: "Saved" });
  const noTime = !f.brief_time || !f.quiet_start || !f.quiet_end;
  const toggleDay = (id: string) => {
    const on = f.brief_days.includes(id);
    const days = DAYS.map((d) => d.id).filter((d) => (d === id ? !on : f.brief_days.includes(d)));
    setF({ ...f, brief_days: days });
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const enabled = flip.isPending ? !!flip.variables : now.enabled;
  return (
    <div className="mx-auto max-w-3xl">
      <Section
        title="Speak up on its own"
        subtitle="A morning brief, and a word during the day when something matters: a clash, a late reminder, a promise that is due."
        action={
          <Switch
            label="Speak up on its own"
            checked={enabled}
            disabled={flip.isPending}
            onCheckedChange={(v) => flip.mutate(v)}
          />
        }
      >
        <p className="text-sm text-foreground/80">
          {enabled
            ? "It is on. These settings are only yours; others in the business have their own."
            : "It is off. It answers when you ask, and never writes to you first."}
        </p>
      </Section>
      <Section title="When" subtitle="All times are on the business's own clock.">
        <form onSubmit={submit} className="space-y-5">
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Morning brief at">
              {(id) => (
                <Input
                  id={id}
                  type="time"
                  required
                  value={f.brief_time}
                  onChange={(e) => setF({ ...f, brief_time: e.target.value })}
                />
              )}
            </Field>
            <Field
              label="Most messages in a day"
              hint="Between 0 and 30, not counting the morning brief. With 0 you only get the brief."
              error={badNudges ? "Give a whole number from 0 to 30." : null}
            >
              {(id) => (
                <Input
                  id={id}
                  type="number"
                  inputMode="numeric"
                  min={0}
                  max={30}
                  required
                  value={f.max_nudges_per_day}
                  onChange={(e) => setF({ ...f, max_nudges_per_day: e.target.value })}
                />
              )}
            </Field>
          </div>
          <fieldset>
            <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">On these days</legend>
            <div className="flex flex-wrap gap-1.5">
              {DAYS.map((d) => {
                const on = f.brief_days.includes(d.id);
                return (
                  <button
                    key={d.id}
                    type="button"
                    aria-pressed={on}
                    onClick={() => toggleDay(d.id)}
                    className={cn(
                      "min-w-14 rounded-full px-3 py-1.5 text-[13px] font-medium",
                      on ? "bg-primary text-primary-foreground" : "bg-muted text-foreground/80 hover:bg-accent",
                    )}
                  >
                    {formatDate(d.date, { weekday: "short", timeZone: "UTC" })}
                  </button>
                );
              })}
            </div>
            <p className="mt-1.5 text-[13px] text-muted-foreground">
              {f.brief_days.length
                ? "On these days it also looks in at midday and at the end of the day. Before a meeting it looks in on any day."
                : "No days chosen, so there is no morning brief."}
            </p>
          </fieldset>
          <div>
            <div className="grid grid-cols-2 gap-5">
              <Field label="Quiet from">
                {(id) => (
                  <Input
                    id={id}
                    type="time"
                    required
                    value={f.quiet_start}
                    onChange={(e) => setF({ ...f, quiet_start: e.target.value })}
                  />
                )}
              </Field>
              <Field label="Quiet until">
                {(id) => (
                  <Input
                    id={id}
                    type="time"
                    required
                    value={f.quiet_end}
                    onChange={(e) => setF({ ...f, quiet_end: e.target.value })}
                  />
                )}
              </Field>
            </div>
            <p className="mt-1.5 text-[13px] text-muted-foreground">
              Nothing is sent to you in between. The morning brief still comes at its time.
            </p>
          </div>
          {enabled ? null : <Notice>These apply once it may speak up on its own again.</Notice>}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-[13px] text-muted-foreground">
              Where it writes to you is under <Go to={hubPath(bid, "reach")}>How it reaches you</Go>.
            </p>
            <Button
              type="submit"
              variant="primary"
              loading={save.isPending}
              disabled={!Object.keys(changes).length || badNudges || noTime}
            >
              Save
            </Button>
          </div>
        </form>
      </Section>
    </div>
  );
}
