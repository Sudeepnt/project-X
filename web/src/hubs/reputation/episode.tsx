/** One episode: from an idea, to a recording with notes, to being out. */

import { useEffect, useState } from "react";
import { Facts, FormSheet, Loaded, Section } from "@/components/kit";
import { HandHere } from "@/components/review";
import { Button, EmptyState, Field, Input, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatDuration, formatNumber } from "@/lib/format";
import { gpath, useAction, useApi } from "@/lib/queries";
import { SayNo } from "./card";
import { looksWeb, touched, useYes, webAddress } from "./data";
import { Back, Note, Out, Pill, Reading, RecordHead } from "./parts";
import type { Episode } from "./types";
import { episodeWord, onItsWay } from "./words";

const clock = (s: number): string => {
  const m = Math.floor(s / 60);
  const h = Math.floor(m / 60);
  const two = (n: number) => String(n).padStart(2, "0");
  return h ? `${h}:${two(m % 60)}:${two(s % 60)}` : `${m}:${two(s % 60)}`;
};

export function EpisodePage({ bid, id }: { bid: string; id: string }) {
  const list = useApi<{ items: Episode[] }>(gpath(bid, "/podcast/episodes"));
  return (
    <div>
      <Back bid={bid} tab="shows">
        Podcast and events
      </Back>
      <Loaded query={list}>
        {(d) => {
          const e = d.items.find((x) => x.id === id);
          if (!e) return <EmptyState title="This is no longer here" body="The episode may have been removed." />;
          return <One bid={bid} e={e} />;
        }}
      </Loaded>
    </div>
  );
}

function One({ bid, e }: { bid: string; e: Episode }) {
  const [recording, setRecording] = useState(false);
  const waiting = e.status !== "published" && e.decision_status === "pending" && e.decision_id;
  const out = useAction(() => api.post<Episode>(gpath(bid, `/podcast/episodes/${e.id}/publish`)), {
    invalidate: touched(bid),
    success: "Ready. It goes out when you say yes.",
  });
  const yes = useYes(bid, "Approved. It goes out in a moment.");
  const back = useAction(() => api.post(gpath(bid, `/podcast/episodes/${e.id}/take-off`)), {
    invalidate: touched(bid),
    success: "It is off your podcast",
  });
  const leaving = onItsWay(e);
  const canRecord = (e.status === "planned" || e.status === "recorded") && !leaving;
  const ready = (e.status === "recorded" || e.status === "pulled") && !waiting && !leaving;
  return (
    <>
      <RecordHead
        title={e.title}
        under={
          <>
            <span>Episode {formatNumber(e.number)}</span>
            {e.guest ? <span>With {e.guest}</span> : null}
            <Pill word={episodeWord(e)} />
          </>
        }
        actions={
          <>
            {canRecord ? (
              <Button variant={e.status === "planned" ? "primary" : "secondary"} onClick={() => setRecording(true)}>
                {e.status === "planned" ? "Add the recording" : "Change the recording"}
              </Button>
            ) : null}
            {ready ? (
              <Button variant="primary" loading={out.isPending} onClick={() => out.mutate()}>
                {e.status === "pulled" ? "Put it out again" : "Prepare to publish"}
              </Button>
            ) : null}
            {e.status === "published" ? (
              <Button
                loading={back.isPending}
                onClick={async () =>
                  (await ask({
                    title: "Take this episode off?",
                    body: "It leaves your podcast link. Apps that already copied it may keep showing it for a while. You can put it out again.",
                    confirmLabel: "Take it off",
                    destructive: true,
                  })) && back.mutate()
                }
              >
                Take it off
              </Button>
            ) : null}
          </>
        }
      />
      {waiting ? (
        <Note tone="warning" className="mb-5">
          <p>
            <span className="font-medium">Waiting for your yes.</span> Read the notes below. When you approve, the
            episode appears on your podcast link and in every app that uses it.
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <Button size="sm" variant="primary" loading={yes.isPending} onClick={() => yes.mutate({ id: waiting })}>
              Approve and publish
            </Button>
            <SayNo bid={bid} id={waiting} label="Not yet" />
          </div>
          <HandHere bid={bid} id={waiting} className="mt-2.5" />
        </Note>
      ) : null}
      {leaving ? <Note className="mb-5">You said yes. The episode is going out now.</Note> : null}
      {e.status === "planned" ? (
        <Note className="mb-5">
          Next: record it with any app, put the sound file somewhere with its own web link, then add that link here.
        </Note>
      ) : null}
      <div className="grid items-start gap-x-5 lg:grid-cols-[2fr_1fr]">
        <Section title="Notes for listeners" subtitle="Written from what was said. They go out with the episode.">
          {e.notes ? (
            <Reading>{e.notes}</Reading>
          ) : (
            <p className="text-sm text-foreground/80">
              {canRecord
                ? "Add the words that were said, and we write the notes and the chapters."
                : "This episode went out without notes."}
            </p>
          )}
          {e.chapters.length ? (
            <ol className="mt-4 space-y-1.5 text-sm">
              {e.chapters.map((c) => (
                <li key={`${c.at}-${c.title}`} className="flex gap-3">
                  <span className="w-14 shrink-0 text-muted-foreground tabular">{clock(c.at)}</span>
                  <span className="min-w-0 break-words">{c.title}</span>
                </li>
              ))}
            </ol>
          ) : null}
        </Section>
        <Section title="The recording">
          <Facts
            rows={[
              [
                "Sound file",
                e.audio_url ? (
                  <Out key="a" href={e.audio_url}>
                    Listen
                  </Out>
                ) : (
                  "Not added yet"
                ),
              ],
              ["Length", e.duration_s ? formatDuration(e.duration_s / 60) : null],
              ["Out since", e.published_at ? formatDate(e.published_at) : null],
            ]}
          />
        </Section>
      </div>
      {e.transcript ? (
        <details className="mb-5 rounded-xl bg-card p-5 ring-1 ring-border">
          <summary className="cursor-pointer text-sm font-medium">Everything that was said</summary>
          <Reading className="mt-3 max-h-96 overflow-y-auto">{e.transcript}</Reading>
        </details>
      ) : null}
      <Recording bid={bid} e={e} open={recording} onClose={() => setRecording(false)} />
    </>
  );
}

function Recording({ bid, e, open, onClose }: { bid: string; e: Episode; open: boolean; onClose: () => void }) {
  const [f, setF] = useState({ url: "", minutes: "", mb: "", words: "" });
  // biome-ignore lint/correctness/useExhaustiveDependencies: a refresh behind the open form must not undo typing
  useEffect(() => {
    if (open)
      setF({
        url: e.audio_url ?? "",
        minutes: e.duration_s ? String(Math.round(e.duration_s / 60)) : "",
        mb: "",
        words: e.transcript ?? "",
      });
  }, [open]);
  const keep = useAction(
    () =>
      api.post(gpath(bid, `/podcast/episodes/${e.id}/record`), {
        audio_url: webAddress(f.url),
        duration_s: f.minutes ? Math.round(Number(f.minutes) * 60) : null,
        audio_bytes: f.mb ? Math.round(Number(f.mb) * 1_000_000) : null,
        transcript: f.words.trim() || null,
      }),
    {
      invalidate: touched(bid),
      success: f.words.trim() ? "Saved. The notes are written." : "Saved",
      onSuccess: onClose,
    },
  );
  const link = webAddress(f.url);
  const bad = f.url.trim() !== "" && !(looksWeb(link) && link.toLowerCase().startsWith("https://"));
  const number = (t: string) => t.replace(/[^0-9.]/g, "").slice(0, 7);
  const wrong = [f.minutes, f.mb].some((n) => n !== "" && !(Number(n) > 0));
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="The recording"
      submit="Save"
      pending={keep.isPending}
      disabled={!f.url.trim() || bad || wrong}
      onSubmit={() => keep.mutate()}
    >
      <Field
        label="Link to the sound file"
        hint="The file itself, usually ending in .mp3. The link must start with https."
        error={bad ? "Use a full link that starts with https." : null}
      >
        {(id) => <Input id={id} maxLength={480} value={f.url} onChange={(x) => setF({ ...f, url: x.target.value })} />}
      </Field>
      <Field label="Length in minutes" hint="Podcast apps show it to listeners.">
        {(id) => (
          <Input
            id={id}
            inputMode="decimal"
            className="max-w-32"
            value={f.minutes}
            onChange={(x) => setF({ ...f, minutes: number(x.target.value) })}
          />
        )}
      </Field>
      <Field
        label="What was said"
        hint="Paste the text from your recording app. We write the notes and chapters from it."
      >
        {(id) => (
          <Textarea
            id={id}
            className="min-h-48"
            maxLength={500_000}
            value={f.words}
            onChange={(x) => setF({ ...f, words: x.target.value })}
          />
        )}
      </Field>
      <Field label="File size in MB" hint="Some podcast apps ask for it. Leave it empty if you are not sure.">
        {(id) => (
          <Input
            id={id}
            inputMode="decimal"
            className="max-w-32"
            value={f.mb}
            onChange={(x) => setF({ ...f, mb: number(x.target.value) })}
          />
        )}
      </Field>
    </FormSheet>
  );
}
