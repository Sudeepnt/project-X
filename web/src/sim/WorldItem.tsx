/**
 * One thing that came out in the world, said for this business: what it is, what it could mean in the business's own
 * figures, and what to do. Nothing changes by reading it: a new price waits for a yes or runs as a test.
 */
import { ExternalLink } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Badge, Button, Segmented } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { formatDay, formatMoney } from "@/lib/format";
import { Link } from "@/lib/nav";
import type { Asking, Place } from "./data";
import { answerWord, inWords, newsWord } from "./words";
import { type Choice, type Effect, type OutsideItem, useAnswer } from "./world";

const PLAIN_LINK = "inline-flex h-8 items-center rounded-md bg-accent px-3 text-[13px] font-medium hover:brightness-95";

function Side({ title, less, children }: { title: string; less: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg bg-card p-3">
      <p className="text-[13px] text-muted-foreground">{title}</p>
      <p className="tabular mt-0.5 break-words text-[17px] font-semibold">{less}</p>
      {children ? <div className="mt-2">{children}</div> : null}
    </div>
  );
}

/** Leave the price or charge less, side by side, for as many customers going to it as the reader picks. */
function Figures({ o, busy, onTry }: { o: OutsideItem; busy?: boolean; onTry?: (a: Asking) => void }) {
  const e: Effect = o.effect;
  const near = e.choices.find((c) => Math.abs(c.takes - e.take) < 0.005) ?? e.choices[0];
  const [takes, setTakes] = useState(String(near?.takes ?? ""));
  const c: Choice | undefined = e.choices.find((x) => String(x.takes) === takes) ?? near;
  if (!c || !e.share || c.loses_minor == null || c.loses_with_cut_minor == null) return null;
  const less = (minor: number) => `${formatMoney(minor, e.currency)} less a year`;
  const cut = `${Math.round(c.cut * 100)}%`;
  const rival = (e.what as { rival?: Record<string, unknown> } | null)?.rival;
  const kind = o.work_name.toLowerCase();
  const attempt = (words: string, more: Record<string, unknown>) =>
    onTry && rival ? (
      <Button
        size="sm"
        disabled={busy}
        aria-label={`See it in the simulation: ${words}`}
        onClick={() => onTry({ text: words, what: { rival: { ...rival, ...more } } })}
      >
        See it in the simulation
      </Button>
    ) : null;
  return (
    <div className="mt-3 rounded-xl bg-muted p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[13px] font-medium">How many of these customers might go to it?</p>
        <Segmented
          size="sm"
          value={takes}
          onChange={setTakes}
          options={e.choices.map((x) => ({ value: String(x.takes), label: inWords(x.takes) }))}
        />
      </div>
      <div className="mt-2.5 grid gap-2.5 sm:grid-cols-2">
        <Side title="If you leave the price" less={less(c.loses_minor)}>
          {attempt(`A new tool takes ${inWords(c.takes)} of our ${kind} customers`, {
            takes_pct: Math.round(c.takes * 100),
          })}
        </Side>
        <Side title={`If you charge ${cut} less`} less={less(c.loses_with_cut_minor)}>
          {attempt(`A new tool takes ${inWords(c.takes)} of our ${kind} customers, and we charge ${cut} less`, {
            takes_pct: Math.round(c.takes * 500) / 10,
            cut_pct: Math.round(c.cut * 100),
          })}
        </Side>
      </div>
      <p className="mt-2.5 text-xs text-muted-foreground">
        {e.measured && Math.abs(c.takes - e.take) < 0.005
          ? `${inWords(c.takes)} is what your deals show since it came out. `
          : "Nobody can know yet how many will go, so pick what you believe. "}
        It takes the {formatMoney(e.won_minor, e.currency)} you won with this work in the last year, and assumes that a
        lower price keeps half of those who would go.
      </p>
    </div>
  );
}

export function WorldItem({
  o,
  place,
  chosen,
  first,
  busy,
  onTry,
  onPrice,
}: {
  o: OutsideItem;
  place: Place;
  /** The one a notice or an opinion led to: marked, and brought into view. */
  chosen?: boolean;
  /** The one that matters most: its step is the one filled button of the page. */
  first?: boolean;
  busy?: boolean;
  onTry?: (a: Asking) => void;
  onPrice?: (o: OutsideItem) => void;
}) {
  const answer = useAnswer(place);
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (chosen) ref.current?.scrollIntoView?.({ block: "center" });
  }, [chosen]);
  const kind = newsWord(o.kind);
  const lines = o.effect.lines.filter((l) => l.suggested_minor < l.now_minor);
  const open = o.state === "told" && !place.desk;
  const say = (word: string) => answer.mutate({ id: o.id, answer: word });
  return (
    <li ref={ref} className={chosen ? "border-s-[3px] border-brand px-4 py-5 sm:px-5" : "px-4 py-5 sm:px-5"}>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone={kind.tone}>{kind.label}</Badge>
        {o.checked ? <Badge tone="good">Checked by our team</Badge> : <Badge>Not checked by a person yet</Badge>}
        {o.answer ? <Badge>{answerWord(o.answer)}</Badge> : null}
      </div>
      <h3 className="mt-2 break-words text-[15px] font-medium leading-snug">
        {o.url ? (
          <a href={o.url} target="_blank" rel="noopener noreferrer nofollow" className="hover:underline">
            {o.title} <ExternalLink className="inline size-3.5 text-muted-foreground" aria-label="(opens their page)" />
          </a>
        ) : (
          o.title
        )}
      </h3>
      <p className="mt-0.5 text-[13px] text-muted-foreground">
        {[o.source, formatDay(o.published_on ?? o.found_on), o.price_text ? `its price ${o.price_text}` : ""]
          .filter(Boolean)
          .join(", ")}
      </p>
      {o.says ? <p className="mt-2 max-w-[72ch] break-words text-sm text-foreground/80">{o.says}</p> : null}
      {o.note ? (
        <p className="mt-2 max-w-[72ch] break-words text-sm">
          <span className="font-medium">Our team says: </span>
          {o.note}
        </p>
      ) : null}
      <dl className="mt-3 max-w-[72ch] space-y-2 text-sm">
        <div>
          <dt className="font-medium">What it means for {place.desk ? "them" : "you"}</dt>
          <dd className="break-words text-foreground/80">{o.means}</dd>
        </div>
        {o.do ? (
          <div>
            <dt className="font-medium">What we would do</dt>
            <dd className="break-words text-foreground/80">{o.do}</dd>
          </div>
        ) : null}
      </dl>
      <Figures o={o} busy={busy} onTry={onTry} />
      {open ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {lines.some((l) => l.on_list) && onPrice ? (
            <Button size="sm" variant={first ? "primary" : "secondary"} onClick={() => onPrice(o)}>
              Lower the price
            </Button>
          ) : o.do ? (
            <Link
              to={
                (lines.length
                  ? areaPath(place.bid, "website", "sell")
                  : areaPath(place.bid, "sales", "prices")) as string
              }
              className={PLAIN_LINK}
            >
              {lines.length ? "Change it on your website" : "Open your prices"}
            </Link>
          ) : null}
          <Button size="sm" disabled={answer.isPending} onClick={() => say("watching")}>
            Keep an eye on it
          </Button>
          <Button size="sm" variant="ghost" disabled={answer.isPending} onClick={() => say("not_us")}>
            Not about us
          </Button>
        </div>
      ) : null}
    </li>
  );
}
