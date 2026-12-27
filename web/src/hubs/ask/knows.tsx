/** What it knows about you and the business: everything it keeps, in the open, to correct or wipe. */
import { Pin, Search } from "lucide-react";
import { useState } from "react";
import { LoadedList, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, Input, Sheet, Switch } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api, errorMessage } from "@/lib/api";
import { useAction, useApi, useList } from "@/lib/queries";
import { NoteForm } from "./note-form";
import { Chips, dayOnly, dayTime, NOTE_KINDS, Notice, noteKind, paths, Rows, useZone } from "./parts";
import { useTyped } from "./typed";
import type { Note } from "./types";

const pinnedFirst = (rows: Note[]) => [...rows].sort((a, b) => Number(b.pinned) - Number(a.pinned));

/** Where one note came from, as a sentence. */
function origin(n: Note): string {
  if (n.source === "person") return "You added this";
  if (n.evidence) return `You said: “${n.evidence}”`;
  return "Learned from what you said";
}

export function KnowsTab({ bid }: { bid: string }) {
  const zone = useZone(bid);
  const [kind, setKind] = useState("all");
  const [typed, setTyped, q] = useTyped();
  const [open, setOpen] = useParam("note");
  const [adding, setAdding] = useState(false);
  const query = new URLSearchParams();
  if (kind !== "all") query.set("kind", kind);
  if (q) query.set("q", q);
  const notes = useList<Note>(`${paths(bid).notes}${query.size ? `?${query}` : ""}`);
  const filtered = !!q || kind !== "all";
  const add = (
    <Button variant="primary" onClick={() => setAdding(true)}>
      Tell it something
    </Button>
  );
  return (
    <>
      <Section
        flush
        title="What it knows"
        subtitle="It learns as you talk to it, and keeps this in mind when it helps you. Open one to correct it or wipe it."
        action={add}
      >
        <div className="space-y-2 px-5 pb-3">
          <div className="relative max-w-md">
            <Search className="pointer-events-none absolute top-3 start-3 size-4 text-muted-foreground" aria-hidden />
            <Input
              type="search"
              aria-label="Search what it knows"
              placeholder="Search what it knows"
              className="ps-9"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
            />
          </div>
          <Chips
            label="Show"
            value={kind}
            onChange={setKind}
            options={[{ value: "all", label: "All" }, ...NOTE_KINDS.map((k) => ({ value: k.id, label: k.many }))]}
          />
        </div>
        <LoadedList list={notes}>
          {(rows) =>
            rows.length ? (
              <Rows label="What it knows">
                {pinnedFirst(rows).map((n) => (
                  <li key={n.id}>
                    <button
                      type="button"
                      onClick={() => setOpen(n.id)}
                      className="block w-full px-5 py-3.5 text-start hover:bg-muted"
                    >
                      <span className="flex items-start gap-2 text-sm font-medium">
                        {n.pinned ? (
                          <Pin className="mt-1 size-3.5 shrink-0 text-link" aria-label="Always kept in mind" />
                        ) : null}
                        <span className="min-w-0 break-words">{n.value}</span>
                      </span>
                      <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted-foreground">
                        <Badge>{noteKind(n.kind)}</Badge>
                        {n.user_id ? null : <Badge tone="accent">Whole business</Badge>}
                        {n.data?.due_at ? <Badge tone="warning">Due {dayOnly(n.data.due_at, zone)}</Badge> : null}
                        <span className="min-w-0 break-words">{origin(n)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </Rows>
            ) : filtered ? (
              <EmptyState title="Nothing matches" body="Try other words, or show all of it." />
            ) : (
              <EmptyState
                title="Nothing yet"
                body="It learns as you talk to it. You can also tell it things yourself: how you like meetings, who people are, promises you have made."
                action={add}
              />
            )
          }
        </LoadedList>
        {notes.hasMore ? (
          <div className="border-t border-border px-5 py-3 text-center">
            <Button variant="ghost" size="sm" loading={notes.loadingMore} onClick={() => notes.more()}>
              Show more
            </Button>
          </div>
        ) : null}
      </Section>
      <p className="mb-5 px-1 text-[13px] text-muted-foreground">
        Passwords, card numbers and codes are never kept. Notes marked “Whole business” are seen by everyone in the
        business; the rest are only yours.
      </p>
      {adding ? (
        <NoteForm bid={bid} zone={zone} onClose={() => setAdding(false)} onSaved={() => setAdding(false)} />
      ) : null}
      {open ? <NoteSheet key={open} bid={bid} id={open} zone={zone} onOpen={setOpen} /> : null}
    </>
  );
}

/** One note, with what it said before. */
function NoteSheet({
  bid,
  id,
  zone,
  onOpen,
}: {
  bid: string;
  id: string;
  zone?: string;
  onOpen: (id: string | null) => void;
}) {
  const p = paths(bid);
  const [changing, setChanging] = useState(false);
  const chain = useApi<{ items: Note[] }>(`${p.notes}/${id}/history`);
  const [note, ...older] = chain.data?.items ?? [];
  const refresh = [p.notes, `/api/v1/b/${bid}/reminders`];
  const pin = useAction((pinned: boolean) => api.post(`${p.notes}/${id}/pin`, { pinned }), { invalidate: refresh });
  const forget = useAction(() => api.delete(`${p.notes}/${id}`), {
    invalidate: refresh,
    success: "Forgotten",
    onSuccess: () => onOpen(null),
  });
  const askForget = async () => {
    const sure = await ask({
      title: "Forget this?",
      body: note?.data?.reminder_id
        ? "It is wiped for good, with its earlier versions and the reminder made for it."
        : "It is wiped for good, with its earlier versions.",
      confirmLabel: "Forget it",
      destructive: true,
    });
    if (sure) forget.mutate();
  };
  if (changing && note)
    return (
      <NoteForm
        bid={bid}
        zone={zone}
        note={note}
        onClose={() => setChanging(false)}
        onSaved={(saved) => {
          setChanging(false);
          onOpen(saved.id);
        }}
      />
    );
  const live = note?.status === "active";
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onOpen(null)}
      title={note ? noteKind(note.kind) : "What it knows"}
      footer={
        live ? (
          <>
            <Button variant="ghost" className="text-destructive" loading={forget.isPending} onClick={askForget}>
              Forget it
            </Button>
            <Button variant="primary" onClick={() => setChanging(true)}>
              Change it
            </Button>
          </>
        ) : undefined
      }
    >
      {chain.error ? (
        <Notice tone="critical">{errorMessage(chain.error)}</Notice>
      ) : note ? (
        <div className="space-y-5">
          {live ? null : <Notice>This is an older note. It is no longer used.</Notice>}
          <p className="text-[17px] leading-snug font-medium break-words">{note.value}</p>
          <div className="space-y-1 text-sm text-foreground/80">
            <p className="break-words">{origin(note)}</p>
            <p>{note.user_id ? "Only you see this." : "Everyone in the business sees this."}</p>
            {note.data?.due_at ? <p>Due {dayOnly(note.data.due_at, zone)}. You get a reminder before it.</p> : null}
            {note.confirmed_at ? (
              <p className="text-[13px] text-muted-foreground">Last confirmed {dayTime(note.confirmed_at, zone)}</p>
            ) : null}
          </div>
          {live ? (
            <div className="flex items-center justify-between gap-4 rounded-xl bg-muted px-4 py-3">
              <div>
                <p className="text-sm font-medium">Always keep in mind</p>
                <p className="text-[13px] text-muted-foreground">
                  Used every time it helps you, not only when it seems to fit.
                </p>
              </div>
              <Switch
                label="Always keep in mind"
                checked={pin.isPending ? !!pin.variables : note.pinned}
                onCheckedChange={(v) => pin.mutate(v)}
              />
            </div>
          ) : null}
          {older.length ? (
            <div>
              <h3 className="mb-2 text-sm font-semibold">Earlier versions</h3>
              <ul className="space-y-3">
                {older.map((o) => (
                  <li key={o.id} className="text-sm">
                    <p className="break-words">{o.value}</p>
                    {o.ended_at ? (
                      <p className="text-[13px] text-muted-foreground">Until {dayTime(o.ended_at, zone)}</p>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : (
        <div className="h-24 animate-pulse rounded-xl bg-muted" aria-busy />
      )}
    </Sheet>
  );
}
