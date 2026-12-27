/**
 * What the simulation thinks without being asked: three opinions at most. Each is an estimate with its chance,
 * why, how far to trust it, what it rests on and one thing to do. The thing to do opens a screen or tries a
 * what-if; an opinion never does anything by itself.
 */
import { Telescope } from "lucide-react";
import type { ReactNode } from "react";
import { Loaded } from "@/components/kit";
import { Badge, Button, Card, CardHeader, EmptyState } from "@/components/ui";
import { areaPath, recordPath } from "@/hubs/registry";
import { formatDay, timeAgo } from "@/lib/format";
import { Link } from "@/lib/nav";
import { clientPlace, type Place, useLookAgain, useOpinions } from "./data";
import type { Opinion, OpinionAction, Opinions } from "./types";
import { outcomeWord, setOffBy, trustWord } from "./words";

const EDGE: Record<string, string> = {
  warning: "border-s-[3px] border-warning ps-3",
  good: "border-s-[3px] border-success ps-3",
};

function Details({ o }: { o: Opinion }) {
  const groups: [string, string[] | undefined][] = [
    ["What it is based on", o.based_on],
    ["The guesses it rests on", o.rests_on],
    ["What would make it surer", o.missing],
  ];
  const shown = groups.filter(([, items]) => items?.length);
  if (!shown.length && !o.trust_reason) return null;
  return (
    <details className="mt-2 text-[13px] text-foreground/80">
      <summary className="cursor-pointer text-[13px] font-medium text-link">Why, and what it rests on</summary>
      <div className="mt-2 space-y-2.5">
        {o.trust_reason ? <p className="break-words">{o.trust_reason}</p> : null}
        {shown.map(([title, items]) => (
          <div key={title}>
            <p className="text-xs font-medium text-muted-foreground">{title}</p>
            <ul className="mt-1 list-disc space-y-1 ps-5">
              {(items ?? []).map((x) => (
                <li key={x} className="break-words">
                  {x}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </details>
  );
}

/** The one thing to do: try the what-if here, or open the screen where a person decides. */
function Act({ o, place, onTry }: { o: Opinion; place: Place; onTry?: (a: OpinionAction) => void }): ReactNode {
  const a = o.action;
  if (!a?.label) return null;
  const tries = !!(a.what || a.ask);
  if (tries && onTry)
    return (
      <Button size="sm" onClick={() => onTry(a)}>
        {a.label}
      </Button>
    );
  // One of our own people has no way into the client's screens: the step is shown as words.
  if (place.desk) return <span className="text-[13px] text-muted-foreground">Suggested next step: {a.label}</span>;
  const to = tries
    ? `/b/${place.bid}/what-if?try=${encodeURIComponent(o.id)}`
    : ((a.record?.kind && a.record.id ? recordPath(place.bid, a.record.kind, a.record.id) : null) ??
      (a.area ? areaPath(place.bid, a.area) : null));
  if (!to) return null;
  return (
    <Link
      to={to as string}
      className="inline-flex h-8 items-center rounded-md bg-accent px-3 text-[13px] font-medium hover:brightness-95"
    >
      {a.label}
    </Link>
  );
}

export function OpinionItem({ o, place, onTry }: { o: Opinion; place: Place; onTry?: (a: OpinionAction) => void }) {
  const trust = trustWord(o.trust);
  const outcome = outcomeWord(o.outcome === "open" ? undefined : o.outcome);
  return (
    <li className={EDGE[o.level ?? ""] ?? ""}>
      <p className="break-words text-[15px] leading-snug">{o.say}</p>
      {o.reason ? <p className="mt-1 break-words text-sm text-foreground/80">{o.reason}</p> : null}
      <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1.5">
        {trust ? <Badge tone={trust.tone}>{trust.label}</Badge> : null}
        {outcome ? <Badge tone={outcome.tone}>{outcome.label}</Badge> : null}
        <Act o={o} place={place} onTry={onTry} />
      </div>
      {outcome && o.outcome_note ? <p className="mt-1.5 text-[13px] text-muted-foreground">{o.outcome_note}</p> : null}
      {o.outcome === "open" && o.check_on ? (
        <p className="mt-1.5 text-xs text-muted-foreground">
          It will be set beside what really happened on {formatDay(o.check_on)}.
        </p>
      ) : null}
      <Details o={o} />
    </li>
  );
}

function trackLine(track: Opinions["track"]): string | null {
  if (!track?.checked) return null;
  if (track.checked === 1)
    return track.held
      ? "The one earlier opinion that could be checked held up."
      : "The one earlier opinion that could be checked did not hold up.";
  return `Of ${track.checked} earlier opinions that could be checked, ${track.held} held up.`;
}

export interface OpinionsCardProps {
  place: Place;
  /** Try an opinion's what-if here. Left out: the button leads to the What if page instead. */
  onTry?: (a: OpinionAction) => void;
  /** Show the card even with nothing in it, saying why (a full page). Left out: show nothing at all (a cockpit). */
  always?: boolean;
  title?: string;
  /** The line under the title, when the reader is not the owner the opinions were written for. */
  subtitle?: string;
}

export function OpinionsCard({ place, onTry, always, title, subtitle }: OpinionsCardProps) {
  const query = useOpinions(place);
  const look = useLookAgain(place);
  const again = place.look ? (
    <Button
      size="sm"
      variant="ghost"
      loading={look.isPending}
      onClick={() => look.mutate(undefined, { onSuccess: () => setTimeout(() => query.refetch(), 4000) })}
    >
      Look again
    </Button>
  ) : null;
  if (!always && !query.data?.opinions?.length) return null;
  return (
    <Card>
      <CardHeader
        title={title ?? "What the simulation thinks"}
        subtitle={subtitle ?? query.data?.label ?? "Estimates worked out from the records. Not professional advice."}
        action={always ? again : null}
      />
      <div className="px-5 pb-5">
        <Loaded query={query} rows={2}>
          {(data) => {
            const list = data.opinions ?? [];
            const track = trackLine(data.track);
            const cause = setOffBy(data.set_off_by);
            if (!list.length)
              return (
                <EmptyState
                  icon={<Telescope className="size-6" />}
                  title="It hasn't looked at the numbers yet"
                  body="The simulation looks by itself once a day, and again when a goal or a campaign changes. Nothing is shown until it can work something out from the records."
                  action={again}
                />
              );
            return (
              <>
                <ul className="space-y-5">
                  {list.map((o) => (
                    <OpinionItem key={o.id} o={o} place={place} onTry={onTry} />
                  ))}
                </ul>
                {always && (data.looked_at || track) ? (
                  <p className="mt-5 border-t border-border pt-3 text-xs text-muted-foreground">
                    {data.looked_at ? <span>Numbers last looked at {timeAgo(data.looked_at)}. </span> : null}
                    {data.changed_at && cause ? (
                      <span>
                        These were written {timeAgo(data.changed_at)}, set off by {cause}.{" "}
                      </span>
                    ) : null}
                    {track ? <span>{track}</span> : null}
                  </p>
                ) : null}
              </>
            );
          }}
        </Loaded>
      </div>
    </Card>
  );
}

/**
 * Ready for the cockpit: the current opinions for one business, or nothing at all when there are none.
 * `<SimOpinions bid={bid} />`
 */
export function SimOpinions({ bid }: { bid: string }) {
  return <OpinionsCard place={clientPlace(bid, "cockpit")} />;
}
