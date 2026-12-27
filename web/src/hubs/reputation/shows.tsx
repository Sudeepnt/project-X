/** Your own podcast and your own events. */
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { DataTable, FormSheet, Loaded, Section, useTab } from "@/components/kit";
import { Button, EmptyState, Field, Input, Segmented, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, formatDateTime, formatNumber } from "@/lib/format";
import { gpath, useAction, useApi } from "@/lib/queries";
import { touched, useSaveSettings, useSettings } from "./data";
import { type EventDraft, EventFields, emptyEvent, eventProblem, instant, slugOf } from "./event-fields";
import { ownRecord } from "./links";
import { CopyButton, Pill, useGo } from "./parts";
import type { Episode, OwnEvent } from "./types";
import { episodeWord, eventKind } from "./words";

const PARTS = ["events", "podcast"] as const;

export function ShowsTab({ bid }: { bid: string }) {
  const [part, setPart] = useTab(PARTS, "part");
  return (
    <>
      <Segmented
        className="mb-5"
        value={part}
        onChange={setPart}
        options={[
          { value: "events", label: "Events" },
          { value: "podcast", label: "Podcast" },
        ]}
      />
      {part === "events" ? <Events bid={bid} /> : <Podcast bid={bid} />}
    </>
  );
}

const seats = (e: OwnEvent): string =>
  e.capacity ? `${formatNumber(e.registered)} of ${formatNumber(e.capacity)}` : formatNumber(e.registered);

function Events({ bid }: { bid: string }) {
  const go = useGo();
  const list = useApi<{ items: OwnEvent[] }>(gpath(bid, "/events"));
  const [adding, setAdding] = useState(false);
  const add = (
    <Button variant="primary" size="sm" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Plan an event
    </Button>
  );
  return (
    <>
      <Loaded query={list} rows={3}>
        {(d) => {
          const now = Date.now();
          const open = d.items
            .filter((e) => e.status === "open")
            .sort((a, b) => a.starts_at.localeCompare(b.starts_at));
          const over = d.items.filter((e) => e.status !== "open");
          return (
            <>
              <Section
                title="Coming up"
                subtitle="Each event gets its own sign-up page. Everyone who signs up is reminded the day before."
                action={add}
                flush
              >
                <DataTable
                  label="Coming events"
                  rows={open}
                  rowKey={(e) => e.id}
                  onRowClick={(e) => go(ownRecord(bid, e.id))}
                  empty={
                    <EmptyState
                      title="Nothing planned"
                      body="A tasting, a class, an online talk: people sign up on a page we make for you."
                      action={<Button onClick={() => setAdding(true)}>Plan an event</Button>}
                    />
                  }
                  columns={[
                    { header: "Event", cell: (e) => e.title },
                    { header: "Where", cell: (e) => eventKind(e.kind) },
                    {
                      header: "Starts",
                      cell: (e) => <span className="whitespace-nowrap">{formatDateTime(e.starts_at)}</span>,
                    },
                    { header: "Signed up", cell: (e) => seats(e), align: "right" },
                    {
                      header: "",
                      cell: (e) =>
                        new Date(e.starts_at).getTime() < now ? (
                          <Pill word={{ label: "Say who came", tone: "warning" }} />
                        ) : null,
                    },
                  ]}
                />
              </Section>
              {over.length ? (
                <Section title="Over" flush>
                  <DataTable
                    label="Past events"
                    rows={over}
                    rowKey={(e) => e.id}
                    onRowClick={(e) => go(ownRecord(bid, e.id))}
                    columns={[
                      { header: "Event", cell: (e) => e.title },
                      { header: "Held", cell: (e) => formatDate(e.starts_at) },
                      { header: "Signed up", cell: (e) => formatNumber(e.registered), align: "right" },
                      { header: "Came", cell: (e) => formatNumber(e.attended), align: "right" },
                    ]}
                  />
                </Section>
              ) : null}
            </>
          );
        }}
      </Loaded>
      <NewEvent bid={bid} open={adding} onClose={() => setAdding(false)} />
    </>
  );
}

function NewEvent({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const go = useGo();
  const [f, setF] = useState<EventDraft>(emptyEvent);
  useEffect(() => {
    if (open) setF(emptyEvent);
  }, [open]);
  const add = useAction(
    () =>
      api.post<OwnEvent>(gpath(bid, "/events"), {
        slug: slugOf(f.title, f.at),
        title: f.title.trim(),
        kind: f.kind,
        starts_at: instant(f.at),
        join_url: f.where.trim() || null,
        capacity: f.seats ? Number(f.seats) : null,
      }),
    {
      invalidate: touched(bid),
      success: "Event planned. The sign-up page is ready to share.",
      onSuccess: (e) => {
        onClose();
        go(ownRecord(bid, e.id));
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Plan an event"
      subtitle="We make a page where people sign up. Nobody is invited until you share it."
      submit="Plan event"
      pending={add.isPending}
      disabled={!!eventProblem(f)}
      onSubmit={() => add.mutate()}
    >
      <EventFields value={f} onChange={setF} />
    </FormSheet>
  );
}

function Podcast({ bid }: { bid: string }) {
  const go = useGo();
  const list = useApi<{ feed_url: string; items: Episode[] }>(gpath(bid, "/podcast/episodes"));
  const settings = useSettings(bid);
  const [adding, setAdding] = useState(false);
  const [naming, setNaming] = useState(false);
  const show = settings.data?.podcast;
  return (
    <>
      <Section
        title="Episodes"
        subtitle="Record it anywhere, then add the link to the sound file. We write the notes, and it goes out only after your yes."
        action={
          <Button
            variant="primary"
            size="sm"
            icon={<Plus className="size-4" aria-hidden />}
            onClick={() => setAdding(true)}
          >
            Plan an episode
          </Button>
        }
        flush
      >
        <Loaded query={list}>
          {(d) => (
            <DataTable
              label="Episodes"
              rows={d.items}
              rowKey={(e) => e.id}
              onRowClick={(e) => go(ownRecord(bid, e.id))}
              empty={
                <EmptyState
                  title="No episodes yet"
                  body="Start with one short talk with a customer you like."
                  action={<Button onClick={() => setAdding(true)}>Plan an episode</Button>}
                />
              }
              columns={[
                { header: "Episode", cell: (e) => `${formatNumber(e.number)}. ${e.title}` },
                { header: "Guest", cell: (e) => e.guest || "No guest" },
                { header: "Out since", cell: (e) => (e.published_at ? formatDate(e.published_at) : "Not out yet") },
                { header: "Where it stands", cell: (e) => <Pill word={episodeWord(e)} /> },
              ]}
            />
          )}
        </Loaded>
      </Section>
      <Section
        title="Your show"
        subtitle="Give this link to each podcast app once. New episodes then appear there by themselves."
        action={
          <Button size="sm" onClick={() => setNaming(true)}>
            {show?.title ? "Change name and description" : "Name your show"}
          </Button>
        }
      >
        <Loaded query={list} rows={1}>
          {(d) => (
            <div className="space-y-3 text-sm">
              {show?.title ? (
                <div>
                  <p className="text-sm font-medium">{show.title}</p>
                  <p className="text-foreground/80">{show.description || "No description yet."}</p>
                </div>
              ) : null}
              <div className="flex flex-wrap items-center gap-3">
                <span className="min-w-0 text-[13px] break-all text-muted-foreground">{d.feed_url}</span>
                <CopyButton text={d.feed_url} label="Copy the link" done="Copied. Paste it into the podcast app." />
              </div>
            </div>
          )}
        </Loaded>
      </Section>
      <NewEpisode bid={bid} open={adding} onClose={() => setAdding(false)} />
      <ShowForm bid={bid} open={naming} onClose={() => setNaming(false)} />
    </>
  );
}

function NewEpisode({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const go = useGo();
  const [f, setF] = useState({ title: "", guest: "" });
  useEffect(() => {
    if (open) setF({ title: "", guest: "" });
  }, [open]);
  const add = useAction(
    () => api.post<Episode>(gpath(bid, "/podcast/episodes"), { title: f.title.trim(), guest: f.guest.trim() }),
    {
      invalidate: touched(bid),
      success: "Episode planned",
      onSuccess: (e) => {
        onClose();
        go(ownRecord(bid, e.id));
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Plan an episode"
      submit="Plan episode"
      pending={add.isPending}
      disabled={f.title.trim().length < 3}
      onSubmit={() => add.mutate()}
    >
      <Field label="Title">
        {(id) => (
          <Input id={id} maxLength={200} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        )}
      </Field>
      <Field label="Guest" hint="Leave it empty if you talk alone.">
        {(id) => (
          <Input id={id} maxLength={200} value={f.guest} onChange={(e) => setF({ ...f, guest: e.target.value })} />
        )}
      </Field>
    </FormSheet>
  );
}

/** Languages by their own name, from the browser, so none is written here by hand. */
const SPOKEN = ["en", "hi", "es", "fr", "de", "pt", "it", "ar", "ja", "zh", "ko", "id", "tr", "nl", "pl", "sv"];
function languageName(code: string): string {
  try {
    return new Intl.DisplayNames(undefined, { type: "language" }).of(code) ?? code;
  } catch {
    return code;
  }
}

function ShowForm({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const settings = useSettings(bid);
  const now = settings.data?.podcast;
  const [f, setF] = useState({ title: "", description: "", language: "en" });
  useEffect(() => {
    if (open && now) setF({ ...now, language: now.language || "en" });
  }, [open, now]);
  const keep = useSaveSettings(bid, "Saved", onClose);
  const codes = SPOKEN.includes(f.language) ? SPOKEN : [f.language, ...SPOKEN];
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Your show"
      subtitle="Podcast apps show this to listeners. A change is public as soon as you save it."
      submit="Save"
      pending={keep.isPending}
      disabled={!f.title.trim()}
      onSubmit={() => keep.mutate({ podcast: { ...f, title: f.title.trim(), description: f.description.trim() } })}
    >
      <Field label="Name of the show">
        {(id) => (
          <Input id={id} maxLength={120} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        )}
      </Field>
      <Field label="What it is about">
        {(id) => (
          <Textarea
            id={id}
            maxLength={1000}
            value={f.description}
            onChange={(e) => setF({ ...f, description: e.target.value })}
          />
        )}
      </Field>
      <Field label="Language you speak in">
        {(id) => (
          <Select id={id} value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })}>
            {codes.map((c) => (
              <option key={c} value={c}>
                {languageName(c)}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </FormSheet>
  );
}
