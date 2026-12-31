/** What an answer brought back, as things to read and tap instead of one long sentence. */
import { Download, Mail } from "lucide-react";
import type { AskAnswer, AskLink } from "@/cockpit/ask";
import { ownPath } from "@/components/own/data";
import { sentence, timeAgo } from "@/lib/format";
import { recordPath } from "../registry";
import { dayTime, Go, mailPath } from "./parts";
import type { FullTurn, Hit, Slot, StepResult } from "./types";

const lines = (r: StepResult) => (r.items ?? []).filter((i): i is string => typeof i === "string");
const hits = (r: StepResult) => (r.items ?? []).filter((i): i is Hit => !!i && typeof i === "object");

/** The words of one step, shorter when the list under it says the rest. */
function words(r: StepResult): string {
  if (r.op === "find_free_time" && r.slots?.length) return "You're free at these times. Pick one to book it.";
  if (r.op === "agenda" && lines(r).length) return "Coming up:";
  const found = hits(r).length;
  if (r.op === "look_up" && found) return found === 1 ? "One thing matches." : `${found} things match.`;
  return r.say ?? "";
}

/** The records one answer touched. A card it made shows by itself, with its choices. */
function linksOf(bid: string, results: StepResult[]): AskLink[] {
  return results.flatMap((r) => {
    const reminder = r.reminder_id ? recordPath(bid, "reminder", r.reminder_id) : null;
    const event = r.event_id ? recordPath(bid, "event", r.event_id) : null;
    return [
      ...(reminder ? [{ label: "Open the reminder", to: reminder }] : []),
      ...(event ? [{ label: "Open the meeting", to: event }] : []),
      ...(r.use_id && r.files?.length
        ? [{ label: "See it in the toolbox", to: `/b/${bid}/toolbox?tab=made&made=${r.use_id}` }]
        : []),
    ];
  });
}

/** The card for one exchange: the reply without repeating itself, and only the links that belong to it. */
export function cardFor(bid: string, turn: FullTurn, answer: AskAnswer, fresh: boolean): AskAnswer {
  const results = turn.results ?? [];
  const said = results.map(words).filter(Boolean).join(" ");
  // When it could not help, the places it guessed and the way to a person are what is useful.
  const other = fresh && answer.outcome === "unsure" ? answer.links : [];
  return { ...answer, reply: said || turn.reply, lines: [], links: [...linksOf(bid, results), ...other] };
}

const AGENDA_SHOWN = 12;

export function Found({
  bid,
  zone,
  turn,
  onSlot,
}: {
  bid: string;
  zone?: string;
  turn: FullTurn;
  onSlot: (slot: Slot) => void;
}) {
  const results = turn.results ?? [];
  const failed = results.some((r) => r.ok === false);
  const agenda = results.flatMap((r) => (r.op === "agenda" ? lines(r) : []));
  const slots = results.flatMap((r) => r.slots ?? []);
  const found = results.flatMap(hits);
  const problems = results.flatMap((r) => r.problems ?? []);
  const made = results.flatMap((r) => r.files ?? []).filter((f) => f.url);
  if (!failed && !agenda.length && !slots.length && !found.length && !problems.length && !made.length) return null;
  return (
    <>
      {failed ? (
        <p className="text-[13px] font-medium text-warning">
          {results.some((r) => r.ok) ? "Part of this didn't go through." : "This didn't go through."}
        </p>
      ) : null}
      {made.length ? (
        <ul className="flex flex-wrap gap-1.5">
          {made.map((f) => (
            <li key={f.url}>
              <a
                href={f.url ?? undefined}
                download={f.name}
                className="inline-flex min-h-8 items-center gap-1.5 rounded-full bg-accent px-3 py-1 text-[13px] font-medium text-link hover:brightness-95 pointer-coarse:min-h-10"
              >
                <Download className="size-3.5" aria-hidden />
                {f.name}
              </a>
            </li>
          ))}
        </ul>
      ) : null}
      {agenda.length ? (
        <ul className="space-y-1 text-sm text-foreground/80">
          {agenda.slice(0, AGENDA_SHOWN).map((l, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: two meetings may read the same; the list never reorders
            <li key={`${i}-${l}`} className="break-words">
              {l}
            </li>
          ))}
          {agenda.length > AGENDA_SHOWN ? (
            <li>
              <Go to={`/b/${bid}/calendar`}>See the rest in the calendar</Go>
            </li>
          ) : null}
        </ul>
      ) : null}
      {slots.length ? (
        <div className="flex flex-wrap gap-1.5">
          {slots.map((s) => (
            <button
              key={s.starts_at}
              type="button"
              onClick={() => onSlot(s)}
              className="rounded-full bg-accent px-3 py-1 text-[13px] font-medium text-link hover:brightness-95"
            >
              {dayTime(s.starts_at, zone)}
            </button>
          ))}
        </div>
      ) : null}
      {found.length ? (
        <ul className="space-y-2">
          {found.map((h, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: what was found has no id of its own; the list never reorders
            <li key={`${i}-${h.title ?? ""}`} className="rounded-xl bg-muted px-3.5 py-2.5">
              <p className="text-sm font-medium break-words">
                {h.mail_id ? (
                  <Go to={mailPath(bid, h.mail_id)} className="inline-flex items-start gap-1.5">
                    <Mail className="mt-1 size-3.5 shrink-0" aria-hidden />
                    {h.title || "Open the email"}
                  </Go>
                ) : h.own_id ? (
                  <Go to={ownPath(bid, h.own_id)}>{h.title || "Open it"}</Go>
                ) : (
                  h.title || "Untitled"
                )}
              </p>
              {h.snippet ? (
                <p className="mt-0.5 line-clamp-2 text-[13px] break-words text-foreground/80">{h.snippet}</p>
              ) : null}
              <p className="mt-0.5 text-xs text-muted-foreground">
                {h.app ? sentence(h.app) : "Elsewhere"}
                {h.at ? ` · ${timeAgo(h.at)}` : ""}
              </p>
            </li>
          ))}
        </ul>
      ) : null}
      {problems.length ? (
        <p className="text-[13px] text-warning">Some of your apps couldn't be searched just now.</p>
      ) : null}
    </>
  );
}
