/**
 * What the simulation thinks, without being asked. One component with one reader (`opinionsFrom`): today
 * it reads the three standing questions the engine answers on request; when the server starts keeping
 * automatic opinions, point `OPINIONS_PATH` at that list and this card shows them. With nothing to say
 * (no data yet, an error, a shape it does not know) it shows nothing at all.
 */
import { Telescope } from "lucide-react";
import { Badge, Button, Card, CardHeader } from "@/components/ui";
import { sentence } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, useApi } from "@/lib/queries";

export const OPINIONS_PATH = "/strategy/engine/defaults";

export interface Opinion {
  key: string;
  /** The opinion itself, one sentence, as the server worded it. */
  say: string;
  /** One more line: what would help most, or why. */
  more?: string;
  /** How far to trust it, as the server names it. */
  trust?: string;
  /** What to record so the next one is surer. */
  firmUp?: string;
}

interface Card_ {
  headline?: string;
  goals?: { text?: string }[];
  confidence?: { level?: string; firm_up?: string[] };
}
interface Part {
  status?: string;
  result?: { status?: string };
  card?: Card_;
  text?: string;
}
type Stored = { key?: string; id?: string; say?: string; sentence?: string; headline?: string; text?: string } & {
  more?: string;
  reason?: string;
  trust?: string;
  confidence?: { level?: string; firm_up?: string[] } | string;
};

const ok = (p: Part | undefined) => !!p && (p.status ?? p.result?.status) === "ok";

/** Any answer the server gives, turned into the few opinions worth a founder's glance. Never throws. */
export function opinionsFrom(data: unknown): Opinion[] {
  if (!data || typeof data !== "object") return [];
  const d = data as Record<string, unknown>;
  // A stored list (what the automatic opinions will send): each one already a sentence.
  const list = (Array.isArray(d.opinions) ? d.opinions : Array.isArray(d.items) ? d.items : null) as Stored[] | null;
  if (list) {
    return list
      .map((o, i): Opinion | null => {
        const say = o.say ?? o.sentence ?? o.headline ?? o.text;
        if (!say) return null;
        const conf = typeof o.confidence === "string" ? { level: o.confidence } : o.confidence;
        return {
          key: o.key ?? o.id ?? String(i),
          say,
          more: o.more ?? o.reason,
          trust: o.trust ?? conf?.level,
          firmUp: conf?.firm_up?.[0],
        };
      })
      .filter((o): o is Opinion => !!o)
      .slice(0, 3);
  }
  // Today: the engine's three standing questions.
  const out: Opinion[] = [];
  const goal = d.goal_odds as Part | undefined;
  const cheapest = d.cheapest_change as Part | undefined;
  if (ok(goal) && goal?.card) {
    const say = goal.card.goals?.[0]?.text ?? goal.card.headline;
    if (say)
      out.push({
        key: "goal",
        say,
        more: ok(cheapest) ? cheapest?.text : undefined,
        trust: goal.card.confidence?.level,
        firmUp: goal.card.confidence?.firm_up?.[0],
      });
  }
  const forecast = d.forecast as Part | undefined;
  if (ok(forecast) && forecast?.card?.headline)
    out.push({
      key: "forecast",
      say: forecast.card.headline,
      trust: forecast.card.confidence?.level,
      firmUp: out.length ? undefined : forecast.card.confidence?.firm_up?.[0],
    });
  return out;
}

const TRUST: Record<string, { label: string; tone: "good" | "accent" | "warning" | "neutral" }> = {
  high: { label: "Trust this", tone: "good" },
  medium: { label: "A fair guide", tone: "accent" },
  low: { label: "A rough guide", tone: "warning" },
  none: { label: "Not enough yet", tone: "neutral" },
};

export function Opinions({ bid, onAsk }: { bid: string; onAsk?: (text: string) => void }) {
  const { data } = useApi<unknown>(bpath(bid, OPINIONS_PATH));
  const list = opinionsFrom(data);
  if (!list.length) return null;
  return (
    <Card>
      <CardHeader
        title="What the simulation thinks"
        subtitle="Worked out from your own records. An estimate, not advice."
      />
      <ul className="space-y-4 px-5 pb-5">
        {list.map((o) => {
          const trust = o.trust ? (TRUST[o.trust] ?? { label: sentence(o.trust), tone: "neutral" as const }) : null;
          return (
            <li key={o.key}>
              <p className="text-[15.5px] leading-snug">{o.say}</p>
              {o.more ? <p className="mt-1 text-[14px] text-text-2">{o.more}</p> : null}
              {trust || o.firmUp ? (
                <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted">
                  {trust ? <Badge tone={trust.tone}>{trust.label}</Badge> : null}
                  {o.firmUp ? <span>To make this surer: {o.firmUp}</span> : null}
                </p>
              ) : null}
            </li>
          );
        })}
      </ul>
      <div className="flex flex-wrap gap-2 px-5 pb-5">
        {onAsk ? (
          <Button size="sm" onClick={() => onAsk("What if ")}>
            Ask a what-if
          </Button>
        ) : null}
        <Link to={`/b/${bid}/what-if` as string}>
          <Button size="sm" variant="ghost" icon={<Telescope className="size-4" />}>
            See the working
          </Button>
        </Link>
      </div>
    </Card>
  );
}
