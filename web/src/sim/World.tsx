/**
 * The world outside: what came out that does what this business sells, what it could mean, what to charge instead,
 * and what is watched for the business. For the business itself (`WorldOutside`) and, read only, for our own people.
 */
import { Globe, Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { FormSheet, Loaded, MoneyInput, Section } from "@/components/kit";
import { Button, EmptyState, Field, Input, Segmented, Select } from "@/components/ui";
import { recordPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatDay, formatMoney, timeAgo } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { useAction } from "@/lib/queries";
import type { Asking, Place } from "./data";
import { WorldItem } from "./WorldItem";
import {
  type OutsideItem,
  useAnswered,
  useNewPrice,
  useWatchLess,
  useWatchMore,
  useWorld,
  type Watched,
  type World,
} from "./world";

/* ------------------------------------------------------------------ a lower price */

function PriceSheet({ place, o, onClose }: { place: Place; o: OutsideItem | null; onClose: () => void }) {
  const lines = o?.effect.lines.filter((l) => l.on_list) ?? [];
  const [picked, setPicked] = useState("");
  const [price, setPrice] = useState<number | null>(null);
  const [test, setTest] = useState(true);
  const navigate = useNavigate();
  const line = lines.find((l) => l.name === picked) ?? lines[0];
  // biome-ignore lint/correctness/useExhaustiveDependencies: filled in once for each thing that is opened
  useEffect(() => {
    setPicked(lines[0]?.name ?? "");
    setPrice(lines[0]?.suggested_minor ?? null);
    setTest(true);
  }, [o?.id]);
  const save = useNewPrice(place, (decision) => {
    onClose();
    const to = decision ? recordPath(place.bid, "decision", decision) : null;
    if (!to) toast.success("The test is running. It starts with the next proposal.");
    else
      toast.success("The new price waits for your yes", {
        action: { label: "Open it", onClick: () => navigate({ to: to as string }) },
      });
  });
  const cur = o?.effect.currency ?? "USD";
  const same = price !== null && price === line?.now_minor;
  const under = price !== null && !!line && price > 0 && price < line.lowest_minor;
  return (
    <FormSheet
      open={!!o}
      onClose={onClose}
      title="Lower the price"
      subtitle={o ? `Because of “${o.title}”` : undefined}
      submit={test ? "Start the test" : "Ask for a yes"}
      pending={save.isPending}
      disabled={!line || !price || same}
      onSubmit={() => o && line && price && save.mutate({ id: o.id, line: line.name, new_minor: price, test })}
    >
      {lines.length > 1 ? (
        <Field label="Which price">
          {(id) => (
            <Select
              id={id}
              value={line?.name ?? ""}
              onChange={(e) => {
                setPicked(e.target.value);
                setPrice(lines.find((l) => l.name === e.target.value)?.suggested_minor ?? null);
              }}
            >
              {lines.map((l) => (
                <option key={l.name} value={l.name}>
                  {l.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ) : null}
      <Field
        label={lines.length === 1 && line ? `New price for “${line.name}”` : "New price"}
        error={same ? "That is the price it has now." : null}
        hint={
          line
            ? `${formatMoney(line.now_minor, cur)} now. ${
                under
                  ? `Under ${formatMoney(line.lowest_minor, cur)} you would earn less than by leaving the price, as far as we can tell.`
                  : `Down to ${formatMoney(line.lowest_minor, cur)} it still pays, as far as we can tell.`
              }`
            : null
        }
      >
        {(id) => <MoneyInput id={id} value={price} onChange={setPrice} currency={cur} />}
      </Field>
      <fieldset className="space-y-2">
        <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">How</legend>
        {[
          {
            on: true,
            title: "Try it on half of the new proposals first",
            body: "You see which price earns more before you change it for everyone.",
          },
          {
            on: false,
            title: "Change it for every new proposal",
            body: "It waits for a yes first. Prices already sent don't change.",
          },
        ].map((way) => (
          <label
            key={way.title}
            className="flex cursor-pointer items-start gap-3 rounded-lg border border-border p-3 has-checked:border-brand"
          >
            <input
              type="radio"
              name="how"
              className="mt-0.5 size-4 accent-[var(--brand)]"
              checked={test === way.on}
              onChange={() => setTest(way.on)}
            />
            <span className="text-sm">
              <span className="block font-medium">{way.title}</span>
              <span className="block text-[13px] text-muted-foreground">{way.body}</span>
            </span>
          </label>
        ))}
      </fieldset>
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ what is watched */

type WatchKind = "work" | "words" | "page";

function WatchSheet({
  place,
  world,
  open,
  onClose,
}: {
  place: Place;
  world: World;
  open: boolean;
  onClose: () => void;
}) {
  const [kind, setKind] = useState<WatchKind>("work");
  const [value, setValue] = useState("");
  useEffect(() => {
    if (open) setValue("");
  }, [open]);
  const save = useWatchMore(place, onClose);
  const have = new Set(world.watch.filter((w) => w.kind === "work").map((w) => w.value));
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Watch something more"
      submit="Watch it"
      pending={save.isPending}
      disabled={!value.trim()}
      onSubmit={() => save.mutate({ kind, value: value.trim() })}
    >
      <Segmented
        value={kind}
        onChange={(k) => {
          setKind(k);
          setValue("");
        }}
        options={[
          { value: "work", label: "A kind of work" },
          { value: "words", label: "Your own words" },
          { value: "page", label: "A price page" },
        ]}
      />
      {kind === "work" ? (
        <Field label="Kind of work" hint="We look for new tools that do it, and for new prices and rules.">
          {(id) => (
            <Select id={id} value={value} onChange={(e) => setValue(e.target.value)}>
              <option value="">Choose one</option>
              {world.kinds_of_work
                .filter((w) => !have.has(w.key))
                .map((w) => (
                  <option key={w.key} value={w.key}>
                    {w.name}
                  </option>
                ))}
            </Select>
          )}
        </Field>
      ) : kind === "words" ? (
        <Field
          label="Words to look for"
          hint="They are typed into public sites just as you write them, so leave out the names of your customers. What we find is looked at by a person on our team before you hear of it."
        >
          {(id) => (
            <Input
              id={id}
              value={value}
              maxLength={60}
              placeholder="handmade leather bags"
              onChange={(e) => setValue(e.target.value)}
            />
          )}
        </Field>
      ) : (
        <Field
          label="Address of the page"
          hint="Such as the price page of someone who sells the same. We open it once a day, and tell you when a price on it changes."
        >
          {(id) => (
            <Input
              id={id}
              value={value}
              inputMode="url"
              placeholder="example.com/pricing"
              onChange={(e) => setValue(e.target.value)}
            />
          )}
        </Field>
      )}
    </FormSheet>
  );
}

function about(w: Watched): string {
  if (w.kind === "page") {
    if (w.problem) return w.problem;
    if (!w.read_on) return "It is read within a few hours";
    const seen = w.prices.length ? `Prices on it: ${w.prices.slice(0, 6).join(", ")}` : "No price found on it";
    return `${seen}. Read ${formatDay(w.read_on)}`;
  }
  if (w.kind === "words") return "Your own words";
  return w.origin === "auto" ? "Because you sell it" : "Added by your team";
}

function Watching({ place, world }: { place: Place; world: World }) {
  const [adding, setAdding] = useState(false);
  const less = useWatchLess(place);
  return (
    <Section
      title={place.desk ? "Watched for them" : "Watched for you"}
      subtitle="We look outside for new tools, prices and rules about these. It starts from what the business sells."
      action={
        place.desk ? null : (
          <Button size="sm" onClick={() => setAdding(true)}>
            <Plus className="size-4" aria-hidden /> Add
          </Button>
        )
      }
      flush
    >
      {world.watch.length ? (
        <ul className="divide-y divide-border border-t border-border">
          {world.watch.map((w) => (
            <li key={w.id} className="flex items-center justify-between gap-3 px-4 sm:px-5 py-2.5">
              <div className="min-w-0">
                <p className="break-words text-sm font-medium">{w.label}</p>
                <p className="break-words text-[13px] text-muted-foreground">{about(w)}</p>
              </div>
              {place.desk ? null : (
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label={`Stop watching ${w.label}`}
                  disabled={less.isPending}
                  onClick={() => less.mutate(w.id)}
                >
                  <X className="size-4" aria-hidden />
                </Button>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-4 sm:px-5 pb-5 text-sm text-muted-foreground">
          Nothing yet. {place.desk ? "Their" : "Your"} price list, website and won deals say what the business sells; as
          soon as one of them names a kind of work, it is watched.
        </p>
      )}
      <WatchSheet place={place} world={world} open={adding} onClose={() => setAdding(false)} />
    </Section>
  );
}

/* ------------------------------------------------------------------ the list, and the page */

/** What came out about what this business sells, what matters most first. */
export function OutsideList({
  place,
  world,
  item,
  busy,
  onTry,
}: {
  place: Place;
  world: World;
  item?: string;
  busy?: boolean;
  onTry?: (a: Asking) => void;
}) {
  const [pricing, setPricing] = useState<OutsideItem | null>(null);
  if (!world.items.length)
    return (
      <EmptyState
        icon={<Globe className="size-6" />}
        title={`Nothing new outside about what ${place.desk ? "they sell" : "you sell"}`}
        body={
          world.watch.length
            ? "We keep looking. When something comes out that does the same work, it shows up here with what it could mean."
            : "Once we know what the business sells, we look for new tools that do the same work, and say what they could mean."
        }
      />
    );
  return (
    <>
      <ul className="divide-y divide-border border-t border-border">
        {world.items.map((o, n) => (
          <WorldItem
            key={o.id}
            first={!n}
            o={o}
            place={place}
            chosen={o.id === item}
            busy={busy}
            onTry={onTry}
            onPrice={place.desk ? undefined : setPricing}
          />
        ))}
      </ul>
      <PriceSheet place={place} o={pricing} onClose={() => setPricing(null)} />
    </>
  );
}

function Answered({ place, item }: { place: Place; item?: string }) {
  const [open, setOpen] = useState(!!item);
  const list = useAnswered(place, open);
  return (
    <Section
      title="Already answered"
      action={
        <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Hide" : "Show"}
        </Button>
      }
      flush
    >
      {open ? (
        <Loaded query={list} rows={2}>
          {({ items }) =>
            items.length ? (
              <ul className="divide-y divide-border border-t border-border">
                {items.map((o) => (
                  <WorldItem key={o.id} o={o} place={place} chosen={o.id === item} />
                ))}
              </ul>
            ) : (
              <p className="px-4 sm:px-5 pb-5 text-sm text-muted-foreground">You haven't answered any yet.</p>
            )
          }
        </Loaded>
      ) : null}
    </Section>
  );
}

const listed = (names: string[]) => new Intl.ListFormat("en", { type: "conjunction" }).format(names);

export function WorldOutside({
  place,
  item,
  busy,
  onTry,
}: {
  place: Place;
  /** The one to show first, from a notice or an opinion. */
  item?: string;
  busy?: boolean;
  onTry?: (a: Asking) => void;
}) {
  const query = useWorld(place);
  const look = useAction(() => api.post(`${place.world}/look`), {
    success: "Looking again now",
    onSuccess: () => setTimeout(() => query.refetch(), 4000),
  });
  return (
    <Loaded query={query} rows={3}>
      {(world) => (
        <>
          <Section
            title="New outside, about what you sell"
            subtitle={
              !world.sources.length
                ? "The places we read haven't answered lately. We keep trying."
                : world.looked_at
                  ? `We read ${listed(world.sources)}. Last read ${timeAgo(world.looked_at)}.`
                  : `We read ${listed(world.sources)}, several times a day.`
            }
            action={
              <Button size="sm" variant="ghost" loading={look.isPending} onClick={() => look.mutate()}>
                Look again
              </Button>
            }
            flush
          >
            <OutsideList place={place} world={world} item={item} busy={busy} onTry={onTry} />
          </Section>
          <Watching place={place} world={world} />
          <Answered place={place} item={item && !world.items.some((o) => o.id === item) ? item : undefined} />
        </>
      )}
    </Loaded>
  );
}

/** For our own people: the client's list and what is watched for them, to read before a call. */
export function WorldAtDesk({ place, busy, onTry }: { place: Place; busy?: boolean; onTry?: (a: Asking) => void }) {
  const query = useWorld(place);
  return (
    <Loaded query={query} rows={3}>
      {(world) => (
        <>
          <Section title="New outside, about what they sell" subtitle="Just as the client reads it" flush>
            <OutsideList place={place} world={world} busy={busy} onTry={onTry} />
          </Section>
          <Watching place={place} world={world} />
        </>
      )}
    </Loaded>
  );
}
