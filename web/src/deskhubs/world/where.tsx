/** Where we look, and whether it works: the public sites, the feeds we follow, and the public figures in use. */
import { Plus, X } from "lucide-react";
import { useState } from "react";
import { Facts, FormSheet, Loaded, Section } from "@/components/kit";
import { Badge, Button, Field, Input, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDay, formatNumber, formatPercent, timeAgo } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import { newsWord } from "@/sim/words";
import { type Feed, KINDS, type Where as WhereData, WORLD } from "./types";

const STATE: Record<string, { label: string; tone: "good" | "warning" | "neutral" }> = {
  ok: { label: "Working", tone: "good" },
  trouble: { label: "Not answering", tone: "warning" },
  waiting: { label: "Not read yet", tone: "neutral" },
};

function FeedSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [url, setUrl] = useState("");
  const [name, setName] = useState("");
  const [kind, setKind] = useState("news");
  const save = useAction(() => api.post(`${WORLD}/feeds`, { url, name, kind }), {
    invalidate: [WORLD],
    success: "We follow it from now on",
    onSuccess: () => {
      setUrl("");
      setName("");
      onClose();
    },
  });
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Follow a feed"
      subtitle="Many sites publish their news as a feed (RSS or Atom). We read it several times a day and keep what is about our clients' work."
      submit="Follow it"
      pending={save.isPending}
      disabled={url.trim().length < 4}
      onSubmit={() => save.mutate()}
    >
      <Field label="Address of the feed" hint="Often it ends in /feed, /rss or .xml.">
        {(id) => <Input id={id} value={url} inputMode="url" onChange={(e) => setUrl(e.target.value)} />}
      </Field>
      <Field label="Name" hint="Leave it empty to use the site's address.">
        {(id) => <Input id={id} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="What it mostly brings">
        {(id) => (
          <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
            {KINDS.map((k) => (
              <option key={k.value} value={k.value}>
                {k.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </FormSheet>
  );
}

/** "inflation:IN" and "rate:USD:INR", as the server keeps them, in words. */
function figure(key: string, value: number): [string, string] {
  const [kind, a, b] = key.split(":");
  if (kind === "inflation") return [`Prices rise a year, ${a}`, formatPercent(value)];
  if (kind === "rate") return [`1 ${a} in ${b}`, value.toLocaleString(undefined, { maximumFractionDigits: 4 })];
  return [key, String(value)];
}

export function Where() {
  const query = useApi<WhereData>(`${WORLD}/where`);
  const [adding, setAdding] = useState(false);
  const stop = useAction((id: string) => api.delete(`${WORLD}/feeds/${id}`), {
    invalidate: [WORLD],
    success: "Not followed any more",
  });
  const end = async (f: Feed) => {
    const sure = await ask({
      title: `Stop following ${f.name}?`,
      body: "What it brought so far stays.",
      confirmLabel: "Stop following it",
    });
    if (sure) stop.mutate(f.id);
  };
  return (
    <Loaded query={query}>
      {(w) => (
        <>
          <Section
            title="Public sites we search"
            subtitle={`${formatNumber(w.searches)} searches are in use. They hold general words about the work only, never a client's name.`}
            flush
          >
            <ul className="divide-y divide-border border-t border-border">
              {w.sources.map((s) => {
                const state = STATE[s.state] ?? { label: s.state, tone: "neutral" as const };
                return (
                  <li key={s.key} className="flex items-start justify-between gap-3 px-4 sm:px-5 py-3">
                    <div className="min-w-0">
                      <p className="text-sm font-medium">{s.name}</p>
                      <p className="break-words text-[13px] text-foreground/80">{s.about}</p>
                      <p className="break-words text-[13px] text-muted-foreground">
                        {s.worked_at ? `Last read ${timeAgo(s.worked_at)}` : "Not read yet"}
                        {s.problem ? `. Last trouble: ${s.problem}` : ""}
                      </p>
                    </div>
                    <Badge tone={state.tone}>{state.label}</Badge>
                  </li>
                );
              })}
            </ul>
          </Section>
          <Section
            title="Feeds we follow"
            subtitle="Chosen by us, one by one"
            action={
              <Button size="sm" onClick={() => setAdding(true)}>
                <Plus className="size-4" aria-hidden /> Follow a feed
              </Button>
            }
            flush
          >
            {w.feeds.length ? (
              <ul className="divide-y divide-border border-t border-border">
                {w.feeds.map((f) => (
                  <li key={f.id} className="flex items-center justify-between gap-3 px-4 sm:px-5 py-2.5">
                    <div className="min-w-0">
                      <p className="break-words text-sm font-medium">{f.name}</p>
                      <p className="break-all text-[13px] text-muted-foreground">
                        {newsWord(f.kind).label}, {f.url}
                      </p>
                      <p className="break-words text-[13px] text-muted-foreground">
                        {f.problem || (f.read_at ? `Last read ${timeAgo(f.read_at)}` : "Not read yet")}
                      </p>
                    </div>
                    <Button
                      size="icon"
                      variant="ghost"
                      aria-label={`Stop following ${f.name}`}
                      disabled={stop.isPending}
                      onClick={() => end(f)}
                    >
                      <X className="size-4" aria-hidden />
                    </Button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="px-4 sm:px-5 pb-5 text-sm text-muted-foreground">
                None yet. Add the news page of a maker our clients should know about, or of an office that sets rules.
              </p>
            )}
          </Section>
          {w.figures.length ? (
            <Section title="Public figures in use" subtitle="The simulation counts with these">
              <Facts
                rows={w.figures.map((f): [string, React.ReactNode] => {
                  const [label, value] = figure(f.key, f.value);
                  return [
                    label,
                    <>
                      {value} (
                      <a href={f.url} target="_blank" rel="noopener noreferrer" className="text-link">
                        {f.source}, {/^\d{4}$/.test(f.as_of) ? f.as_of : formatDay(f.as_of)}
                      </a>
                      )
                    </>,
                  ];
                })}
              />
            </Section>
          ) : null}
          <FeedSheet open={adding} onClose={() => setAdding(false)} />
        </>
      )}
    </Loaded>
  );
}
