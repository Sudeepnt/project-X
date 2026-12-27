/** Speaking: the text organisers ask for, and every talk from "might apply" to "done". */
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { DataTable, Facts, FormSheet, Loaded, Section } from "@/components/kit";
import { Button, EmptyState, Field, Input, Select, Sheet, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { gpath, useAction, useApi } from "@/lib/queries";
import { listOf, looksWeb, touched, useSaveSettings, useSettings, webAddress } from "./data";
import { Back, CopyButton, Out, Pill, Reading, RecordHead } from "./parts";
import type { Settings, Talk } from "./types";
import { TALK, talkWord } from "./words";

const today = () => new Date().toLocaleDateString("en-CA");

export function Talks({ bid }: { bid: string }) {
  const talks = useApi<{ items: Talk[] }>(gpath(bid, "/speaking/talks"));
  const bios = useApi<{ short: string; long: string }>(gpath(bid, "/speaking/bios"));
  const settings = useSettings(bid);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [writing, setWriting] = useState(false);
  const one = talks.data?.items.find((t) => t.id === open) ?? null;
  const named = !!settings.data?.founder.name;
  return (
    <>
      <Section
        title="Talks"
        subtitle="We remind you two weeks before a proposal is due, and put a talk on your calendar once they say yes."
        action={
          <Button
            variant="primary"
            size="sm"
            icon={<Plus className="size-4" aria-hidden />}
            onClick={() => setAdding(true)}
          >
            Add a talk
          </Button>
        }
        flush
      >
        <Loaded query={talks} rows={2}>
          {(d) => (
            <DataTable
              label="Talks"
              rows={d.items}
              rowKey={(t) => t.id}
              onRowClick={(t) => setOpen(t.id)}
              empty={
                <EmptyState
                  title="No talks yet"
                  body="Add an event you would like to speak at, even if you have not applied."
                  action={<Button onClick={() => setAdding(true)}>Add a talk</Button>}
                />
              }
              columns={[
                { header: "Event", cell: (t) => t.event },
                { header: "Proposal due", cell: (t) => (t.cfp_deadline ? formatDay(t.cfp_deadline) : "No date") },
                { header: "Day of the talk", cell: (t) => (t.event_date ? formatDay(t.event_date) : "Not known yet") },
                { header: "Where it stands", cell: (t) => <Pill word={talkWord(t.status)} /> },
              ]}
            />
          )}
        </Loaded>
      </Section>

      <Section
        title="About the speaker"
        subtitle="Organisers ask for this every time. Copy the length they want."
        action={
          <Button size="sm" onClick={() => setWriting(true)}>
            {named ? "Change it" : "Fill it in"}
          </Button>
        }
      >
        <Loaded query={bios} rows={1}>
          {(b) =>
            named ? (
              <div className="grid items-start gap-4 md:grid-cols-2">
                {(
                  [
                    ["Short", b.short],
                    ["Long", b.long],
                  ] as const
                ).map(([label, text]) => (
                  <div key={label} className="space-y-2">
                    <div className="flex items-center justify-between gap-3">
                      <h3 className="text-[13px] font-medium text-foreground/80">{label}</h3>
                      <CopyButton text={text} label={`Copy ${label.toLowerCase()} text`} done="Copied" />
                    </div>
                    <Reading>{text}</Reading>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-foreground/80">
                Tell us who speaks for the business and what they know about. We write a short and a long version.
              </p>
            )
          }
        </Loaded>
      </Section>

      <TalkForm bid={bid} open={adding} onClose={() => setAdding(false)} />
      <SpeakerForm bid={bid} open={writing} onClose={() => setWriting(false)} settings={settings.data} />
      <Sheet
        open={!!one}
        onOpenChange={(o) => !o && setOpen(null)}
        title={one?.event ?? ""}
        subtitle="Keep this up to date and we take care of the reminders."
      >
        {one ? <TalkDetails bid={bid} t={one} onGone={() => setOpen(null)} /> : null}
      </Sheet>
    </>
  );
}

function TalkDetails({ bid, t, onGone }: { bid: string; t: Talk; onGone?: () => void }) {
  const [editing, setEditing] = useState(false);
  const remove = useAction(() => api.delete(gpath(bid, `/speaking/talks/${t.id}`)), {
    invalidate: touched(bid),
    success: "Talk removed",
    onSuccess: onGone,
  });
  const [status, setStatus] = useState(t.status);
  const [day, setDay] = useState(t.event_date ?? "");
  useEffect(() => {
    setStatus(t.status);
    setDay(t.event_date ?? "");
  }, [t]);
  const change = useAction(
    () => api.post<Talk>(gpath(bid, `/speaking/talks/${t.id}/status`), { status, event_date: day || null }),
    {
      invalidate: touched(bid),
      success: (r) =>
        r.status === "accepted" && r.event_date && r.event_date >= today()
          ? "Saved, and put on your calendar"
          : "Saved",
    },
  );
  const known = TALK.some(([k]) => k === t.status);
  return (
    <div className="space-y-4">
      <Facts
        rows={[
          ["Now", <Pill key="s" word={talkWord(t.status)} />],
          ["Proposal due", t.cfp_deadline ? formatDay(t.cfp_deadline) : null],
          [
            "Event page",
            t.url ? (
              <Out key="u" href={t.url}>
                Open
              </Out>
            ) : null,
          ],
        ]}
      />
      <Field label="Where it stands">
        {(id) => (
          <Select id={id} value={status} onChange={(e) => setStatus(e.target.value)}>
            {known ? null : <option value={t.status}>{talkWord(t.status).label}</option>}
            {TALK.map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Day of the talk" hint="Once they say yes, we put this day on your calendar.">
        {(id) => <Input id={id} type="date" value={day} onChange={(e) => setDay(e.target.value)} />}
      </Field>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button
          variant="ghost"
          className="me-auto"
          loading={remove.isPending}
          onClick={async () =>
            (await ask({
              title: `Remove ${t.event}?`,
              body: "It goes off this list and its reminders stop.",
              confirmLabel: "Remove it",
              destructive: true,
            })) && remove.mutate()
          }
        >
          Remove
        </Button>
        <Button onClick={() => setEditing(true)}>Change the details</Button>
        <Button
          variant="primary"
          loading={change.isPending}
          disabled={status === t.status && day === (t.event_date ?? "")}
          onClick={() => change.mutate()}
        >
          Save
        </Button>
      </div>
      <TalkForm bid={bid} open={editing} talk={t} onClose={() => setEditing(false)} />
    </div>
  );
}

export function TalkPage({ bid, id }: { bid: string; id: string }) {
  const talks = useApi<{ items: Talk[] }>(gpath(bid, "/speaking/talks"));
  return (
    <div className="max-w-xl">
      <Back bid={bid} tab="press">
        Press and talks
      </Back>
      <Loaded query={talks}>
        {(d) => {
          const t = d.items.find((x) => x.id === id);
          if (!t) return <EmptyState title="This is no longer here" body="The talk may have been removed." />;
          return (
            <>
              <RecordHead title={t.event} />
              <Section title="The talk">
                <TalkDetails bid={bid} t={t} />
              </Section>
            </>
          );
        }}
      </Loaded>
    </div>
  );
}

function TalkForm({
  bid,
  open,
  talk,
  onClose,
}: {
  bid: string;
  open: boolean;
  /** The one to change; left out, a new one is added. */
  talk?: Talk;
  onClose: () => void;
}) {
  const [f, setF] = useState({ event: "", url: "", due: "", day: "" });
  // biome-ignore lint/correctness/useExhaustiveDependencies: filled once, when the form opens
  useEffect(() => {
    if (open)
      setF({
        event: talk?.event ?? "",
        url: talk?.url ?? "",
        due: talk?.cfp_deadline ?? "",
        day: talk?.event_date ?? "",
      });
  }, [open]);
  const path = gpath(bid, "/speaking/talks");
  const add = useAction(
    () =>
      (talk ? api.patch : api.post)(talk ? `${path}/${talk.id}` : path, {
        event: f.event.trim(),
        url: webAddress(f.url),
        cfp_deadline: f.due || null,
        event_date: f.day || null,
      }),
    { invalidate: touched(bid), success: talk ? "Saved" : "Talk added", onSuccess: onClose },
  );
  const badUrl = f.url.trim() !== "" && !looksWeb(webAddress(f.url));
  const wrongOrder = !!f.due && !!f.day && f.due > f.day;
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title={talk ? "Change the details" : "Add a talk"}
      subtitle={talk ? undefined : "An event you would like to speak at."}
      submit={talk ? "Save changes" : "Add talk"}
      pending={add.isPending}
      disabled={f.event.trim().length < 2 || badUrl || wrongOrder}
      onSubmit={() => add.mutate()}
    >
      <Field label="Event">
        {(id) => (
          <Input id={id} maxLength={200} value={f.event} onChange={(e) => setF({ ...f, event: e.target.value })} />
        )}
      </Field>
      <Field label="Event page" error={badUrl ? "This does not look like a web address." : null}>
        {(id) => <Input id={id} maxLength={480} value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />}
      </Field>
      <Field label="Proposal due" hint="The last day you can offer a talk. We remind you two weeks before.">
        {(id) => <Input id={id} type="date" value={f.due} onChange={(e) => setF({ ...f, due: e.target.value })} />}
      </Field>
      <Field label="Day of the talk" error={wrongOrder ? "This is before the proposal is due." : null}>
        {(id) => <Input id={id} type="date" value={f.day} onChange={(e) => setF({ ...f, day: e.target.value })} />}
      </Field>
    </FormSheet>
  );
}

function SpeakerForm({
  bid,
  open,
  onClose,
  settings,
}: {
  bid: string;
  open: boolean;
  onClose: () => void;
  settings?: Settings;
}) {
  const [f, setF] = useState({ name: "", role: "", story: "", topics: "" });
  const founder = settings?.founder;
  useEffect(() => {
    if (open && founder) setF({ ...founder, topics: founder.topics.join(", ") });
  }, [open, founder]);
  const keep = useSaveSettings(bid, "Saved", onClose);
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="About the speaker"
      submit="Save"
      pending={keep.isPending}
      disabled={!f.name.trim()}
      onSubmit={() =>
        keep.mutate({
          founder: {
            name: f.name.trim(),
            role: f.role.trim(),
            story: f.story.trim(),
            topics: listOf(f.topics).slice(0, 12),
          },
        })
      }
    >
      <Field label="Name">
        {(id) => (
          <Input id={id} maxLength={120} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        )}
      </Field>
      <Field label="Job" hint="Such as founder, or head baker.">
        {(id) => (
          <Input id={id} maxLength={120} value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} />
        )}
      </Field>
      <Field label="Their story" hint="One to three sentences, for the long version.">
        {(id) => (
          <Textarea id={id} maxLength={1500} value={f.story} onChange={(e) => setF({ ...f, story: e.target.value })} />
        )}
      </Field>
      <Field label="What they can talk about" hint="Separate subjects with commas.">
        {(id) => <Input id={id} value={f.topics} onChange={(e) => setF({ ...f, topics: e.target.value })} />}
      </Field>
    </FormSheet>
  );
}
