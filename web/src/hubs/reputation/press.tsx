/** Press and talks: stories offered to journalists, who they are, what was written, and speaking at events. */
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { DataTable, FormSheet, Loaded, Section, useTab } from "@/components/kit";
import { Button, EmptyState, Field, Input, Segmented, Select, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatDay, formatNumber } from "@/lib/format";
import { gpath, useAction, useApi } from "@/lib/queries";
import { listOf, looksMail, looksWeb, touched, webAddress } from "./data";
import { ownRecord } from "./links";
import { Out, Pill, useGo } from "./parts";
import { Talks } from "./talks";
import type { Coverage, Journalist, Story } from "./types";

const PARTS = ["press", "talks"] as const;

export function PressTab({ bid }: { bid: string }) {
  const [part, setPart] = useTab(PARTS, "part");
  return (
    <>
      <Segmented
        className="mb-5"
        value={part}
        onChange={setPart}
        options={[
          { value: "press", label: "Press" },
          { value: "talks", label: "Talks" },
        ]}
      />
      {part === "press" ? <Press bid={bid} /> : <Talks bid={bid} />}
    </>
  );
}

const sent = (s: Story) => s.pitches.filter((p) => p.status === "sent" || p.status === "covered").length;
const waiting = (s: Story) => s.pitches.filter((p) => p.status === "pending" || p.status === "by_hand").length;

/** Where a story stands, as one line. */
function Standing({ s }: { s: Story }) {
  if (!s.pitches.length) return <span className="text-muted-foreground">Nobody to offer it to yet</span>;
  const w = waiting(s);
  if (w)
    return (
      <Pill
        word={{ label: w === 1 ? "1 email waits for you" : `${formatNumber(w)} emails wait for you`, tone: "warning" }}
      />
    );
  if (s.pitches.some((p) => p.status === "covered")) return <Pill word={{ label: "Written about", tone: "good" }} />;
  return sent(s) ? (
    <Pill word={{ label: "Offered", tone: "accent" }} />
  ) : (
    <Pill word={{ label: "Not sent", tone: "neutral" }} />
  );
}

function Press({ bid }: { bid: string }) {
  const go = useGo();
  const stories = useApi<{ items: Story[] }>(gpath(bid, "/press/stories"));
  const people = useApi<{ items: Journalist[] }>(gpath(bid, "/press/journalists"));
  const coverage = useApi<{ items: Coverage[] }>(gpath(bid, "/press/coverage"));
  const [telling, setTelling] = useState(false);
  const [person, setPerson] = useState<Journalist | "new" | null>(null);
  const [adding, setAdding] = useState(false);
  return (
    <>
      <Section
        title="Stories you offer"
        subtitle="Tell us the story once. We write a personal email to each journalist who covers it, and send it only after your yes."
        action={
          <Button
            variant="primary"
            size="sm"
            icon={<Plus className="size-4" aria-hidden />}
            onClick={() => setTelling(true)}
          >
            Offer a story
          </Button>
        }
        flush
      >
        <Loaded query={stories} rows={2}>
          {(d) => (
            <DataTable
              label="Stories"
              rows={d.items}
              rowKey={(s) => s.id}
              onRowClick={(s) => go(ownRecord(bid, s.id))}
              empty={
                <EmptyState
                  title="No stories yet"
                  body="An opening, a surprising number, a customer with a good tale: anything their readers would like."
                  action={<Button onClick={() => setTelling(true)}>Offer a story</Button>}
                />
              }
              columns={[
                { header: "Story", cell: (s) => s.headline },
                { header: "Journalists", cell: (s) => formatNumber(s.pitches.length), align: "right" },
                {
                  header: "Started",
                  cell: (s) => <span className="whitespace-nowrap">{formatDate(s.created_at)}</span>,
                },
                { header: "Where it stands", cell: (s) => <Standing s={s} /> },
              ]}
            />
          )}
        </Loaded>
      </Section>

      <Section
        title="Journalists you know"
        subtitle="Each gets a story only when it is about something they write about, and at most once a month."
        action={
          <Button size="sm" icon={<Plus className="size-4" aria-hidden />} onClick={() => setPerson("new")}>
            Add a journalist
          </Button>
        }
        flush
      >
        <Loaded query={people} rows={2}>
          {(d) => (
            <DataTable
              label="Journalists"
              rows={d.items}
              rowKey={(j) => j.id}
              onRowClick={setPerson}
              empty={
                <EmptyState
                  title="Nobody on the list yet"
                  body="Start with the local paper and one or two people who write about your trade."
                  action={<Button onClick={() => setPerson("new")}>Add a journalist</Button>}
                />
              }
              columns={[
                { header: "Name", cell: (j) => j.name },
                { header: "Writes for", cell: (j) => j.outlet },
                { header: "Writes about", cell: (j) => j.beats.join(", ") || "Not filled in" },
                {
                  header: "Last offered a story",
                  cell: (j) => (j.last_pitched_at ? formatDate(j.last_pitched_at) : "Never"),
                },
                {
                  header: "",
                  cell: (j) => (j.do_not_pitch ? <Pill word={{ label: "Left alone", tone: "neutral" }} /> : null),
                },
              ]}
            />
          )}
        </Loaded>
      </Section>

      <Section
        title="Written about you"
        subtitle="Keep every article in one place, to show to customers and to see what brings people in."
        action={
          <Button size="sm" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
            Add an article
          </Button>
        }
        flush
      >
        <Loaded query={coverage} rows={2}>
          {(d) => (
            <DataTable
              label="Articles"
              rows={d.items}
              rowKey={(c) => c.id}
              empty={
                <EmptyState
                  title="Nothing written yet"
                  body="When someone writes about you, add the link here."
                  action={<Button onClick={() => setAdding(true)}>Add an article</Button>}
                />
              }
              columns={[
                { header: "Article", cell: (c) => <Out href={c.url}>{c.title}</Out> },
                { header: "Where", cell: (c) => c.outlet },
                { header: "Date", cell: (c) => <span className="whitespace-nowrap">{formatDay(c.published_on)}</span> },
                { header: "People it brought in", cell: (c) => formatNumber(c.enquiries), align: "right" },
              ]}
            />
          )}
        </Loaded>
      </Section>

      <StoryForm bid={bid} open={telling} onClose={() => setTelling(false)} known={people.data?.items ?? []} />
      <JournalistForm bid={bid} who={person} onClose={() => setPerson(null)} />
      <CoverageForm bid={bid} open={adding} onClose={() => setAdding(false)} stories={stories.data?.items ?? []} />
    </>
  );
}

function StoryForm({
  bid,
  open,
  onClose,
  known,
}: {
  bid: string;
  open: boolean;
  onClose: () => void;
  known: Journalist[];
}) {
  const go = useGo();
  const [f, setF] = useState({ headline: "", angle: "", keywords: "" });
  useEffect(() => {
    if (open) setF({ headline: "", angle: "", keywords: "" });
  }, [open]);
  const offer = useAction(
    () =>
      api.post<{ id: string; pitches: unknown[] }>(gpath(bid, "/press/stories"), {
        headline: f.headline.trim(),
        angle: f.angle.trim(),
        keywords: listOf(f.keywords).slice(0, 20),
      }),
    {
      invalidate: touched(bid),
      success: (r) =>
        r.pitches.length === 0
          ? "Story kept. No journalist on your list writes about this yet."
          : r.pitches.length === 1
            ? "1 email is written and waits for your yes"
            : `${formatNumber(r.pitches.length)} emails are written and wait for your yes`,
      onSuccess: (r) => {
        onClose();
        go(ownRecord(bid, r.id));
      },
    },
  );
  const subjects = [...new Set(known.filter((j) => !j.do_not_pitch).flatMap((j) => j.beats))].slice(0, 8);
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Offer a story"
      subtitle="We match it to the journalists on your list and write each of them a personal email. You approve every one."
      submit="Write the emails"
      pending={offer.isPending}
      disabled={f.headline.trim().length < 5 || f.angle.trim().length < 10}
      onSubmit={() => offer.mutate()}
    >
      <Field label="Headline" hint="How it could read in a newspaper. It is also the subject of the email.">
        {(id) => (
          <Input
            id={id}
            maxLength={200}
            value={f.headline}
            onChange={(e) => setF({ ...f, headline: e.target.value })}
          />
        )}
      </Field>
      <Field label="Why their readers would care" hint="Two to five sentences: what happened, and a fact or a number.">
        {(id) => (
          <Textarea
            id={id}
            className="min-h-32"
            maxLength={4000}
            value={f.angle}
            onChange={(e) => setF({ ...f, angle: e.target.value })}
          />
        )}
      </Field>
      <Field
        label="Subjects"
        hint={
          subjects.length
            ? `Separate them with commas. Your journalists write about: ${subjects.join(", ")}.`
            : "Separate them with commas. They help us find the right journalist."
        }
      >
        {(id) => <Input id={id} value={f.keywords} onChange={(e) => setF({ ...f, keywords: e.target.value })} />}
      </Field>
    </FormSheet>
  );
}

function JournalistForm({ bid, who, onClose }: { bid: string; who: Journalist | "new" | null; onClose: () => void }) {
  const one = who && who !== "new" ? who : null;
  const [f, setF] = useState({ name: "", outlet: "", email: "", beats: "" });
  useEffect(() => {
    if (who)
      setF({
        name: one?.name ?? "",
        outlet: one?.outlet ?? "",
        email: one?.email ?? "",
        beats: (one?.beats ?? []).join(", "),
      });
  }, [who, one]);
  const body = () => ({
    name: f.name.trim(),
    outlet: f.outlet.trim(),
    email: f.email.trim(),
    beats: listOf(f.beats).slice(0, 20),
  });
  const path = gpath(bid, "/press/journalists");
  const keep = useAction(() => (one ? api.patch(`${path}/${one.id}`, body()) : api.post(path, body())), {
    invalidate: touched(bid),
    success: one ? "Saved" : "Added to your list",
    onSuccess: onClose,
  });
  const quiet = useAction((off: boolean) => api.patch(`${path}/${one?.id}`, { do_not_pitch: off }), {
    invalidate: touched(bid),
    success: one?.do_not_pitch ? "They can be offered stories again" : "They won't be offered stories",
    onSuccess: onClose,
  });
  const remove = useAction(() => api.delete(`${path}/${one?.id}`), {
    invalidate: touched(bid),
    success: "Taken off your list",
    onSuccess: onClose,
  });
  const badMail = f.email.trim() !== "" && !looksMail(f.email);
  return (
    <FormSheet
      open={!!who}
      onClose={onClose}
      title={one ? one.name : "Add a journalist"}
      subtitle={one ? `Writes for ${one.outlet}` : "Someone who writes about your trade or your town."}
      submit={one ? "Save changes" : "Add journalist"}
      pending={keep.isPending}
      disabled={f.name.trim().length < 2 || !f.outlet.trim() || !f.email.trim() || badMail}
      onSubmit={() => keep.mutate()}
    >
      <Field label="Name">
        {(id) => (
          <Input id={id} maxLength={200} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        )}
      </Field>
      <Field label="Writes for" hint="The paper, site or programme.">
        {(id) => (
          <Input id={id} maxLength={200} value={f.outlet} onChange={(e) => setF({ ...f, outlet: e.target.value })} />
        )}
      </Field>
      <Field label="Email" error={badMail ? "This does not look like an email address." : null}>
        {(id) => (
          <Input
            id={id}
            type="email"
            maxLength={320}
            value={f.email}
            onChange={(e) => setF({ ...f, email: e.target.value })}
          />
        )}
      </Field>
      <Field
        label="Writes about"
        hint="Separate subjects with commas, such as food, small business. Without one they are never matched to a story."
      >
        {(id) => <Input id={id} value={f.beats} onChange={(e) => setF({ ...f, beats: e.target.value })} />}
      </Field>
      {one ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-muted px-3.5 py-2.5 text-sm">
          <span className="min-w-0 flex-1 text-foreground/80">
            {one.do_not_pitch ? "They are left alone: no stories are offered." : "They asked not to be written to?"}
          </span>
          <Button
            size="sm"
            loading={quiet.isPending}
            onClick={async () =>
              (one.do_not_pitch ||
                (await ask({
                  title: `Leave ${one.name} alone?`,
                  body: "They stay on your list but are not offered stories any more. You can change this later.",
                  confirmLabel: "Leave them alone",
                }))) &&
              quiet.mutate(!one.do_not_pitch)
            }
          >
            {one.do_not_pitch ? "Offer stories again" : "Leave them alone"}
          </Button>
        </div>
      ) : null}
      {one ? (
        <Button
          size="sm"
          variant="plain"
          loading={remove.isPending}
          onClick={async () =>
            (await ask({
              title: `Take ${one.name} off your list?`,
              body: "Their name and address are deleted here.",
              confirmLabel: "Take them off",
              destructive: true,
            })) && remove.mutate()
          }
        >
          Take them off the list
        </Button>
      ) : null}
    </FormSheet>
  );
}

const today = () => new Date().toLocaleDateString("en-CA");

function CoverageForm({
  bid,
  open,
  onClose,
  stories,
}: {
  bid: string;
  open: boolean;
  onClose: () => void;
  stories: Story[];
}) {
  const [f, setF] = useState({ outlet: "", title: "", url: "", day: "", pitch: "" });
  useEffect(() => {
    if (open) setF({ outlet: "", title: "", url: "", day: today(), pitch: "" });
  }, [open]);
  const add = useAction(
    () =>
      api.post(gpath(bid, "/press/coverage"), {
        outlet: f.outlet.trim(),
        title: f.title.trim(),
        url: webAddress(f.url),
        published_on: f.day,
        pitch_id: f.pitch || null,
      }),
    { invalidate: touched(bid), success: "Article added", onSuccess: onClose },
  );
  const offered = stories.flatMap((s) =>
    s.pitches
      .filter((p) => p.status === "sent")
      .map((p) => ({ id: p.id, label: `${p.journalist ?? "Someone"}: ${s.headline}`, outlet: p.outlet })),
  );
  const badUrl = f.url.trim() !== "" && !looksWeb(webAddress(f.url));
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add an article"
      subtitle="Anything written, filmed or broadcast about you."
      submit="Add article"
      pending={add.isPending}
      disabled={!f.outlet.trim() || !f.title.trim() || !f.url.trim() || badUrl || !f.day}
      onSubmit={() => add.mutate()}
    >
      {offered.length ? (
        <Field label="Did it come from a story you offered?">
          {(id) => (
            <Select
              id={id}
              value={f.pitch}
              onChange={(e) => {
                const o = offered.find((x) => x.id === e.target.value);
                setF({ ...f, pitch: e.target.value, outlet: f.outlet || o?.outlet || "" });
              }}
            >
              <option value="">No, or not sure</option>
              {offered.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ) : null}
      <Field label="Title">
        {(id) => (
          <Input id={id} maxLength={300} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        )}
      </Field>
      <Field label="Where it appeared">
        {(id) => (
          <Input id={id} maxLength={200} value={f.outlet} onChange={(e) => setF({ ...f, outlet: e.target.value })} />
        )}
      </Field>
      <Field label="Link" error={badUrl ? "This does not look like a web address." : null}>
        {(id) => <Input id={id} maxLength={480} value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />}
      </Field>
      <Field label="Date">
        {(id) => (
          <Input
            id={id}
            type="date"
            max={today()}
            value={f.day}
            onChange={(e) => setF({ ...f, day: e.target.value })}
          />
        )}
      </Field>
    </FormSheet>
  );
}
