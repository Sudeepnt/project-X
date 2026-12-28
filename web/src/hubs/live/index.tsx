/**
 * Live: the whole business at work on one page. The chart of everyone (/live), one department's board
 * (/live/<department>) and what the Project X people do for this business (/live/projectx). It follows by itself:
 * a light question every few seconds, and the page is read again only when something moved.
 */

import { useParams } from "@tanstack/react-router";
import { ArrowRight, Crown } from "lucide-react";
import type { ReactNode } from "react";
import { areasOfDepartment, visibleAreas } from "@/cockpit/places";
import { DecisionPanel } from "@/components/decision";
import type { Opens, Ways } from "@/components/floor/board";
import { OrgChart, OwnRow } from "@/components/floor/chart";
import {
  type Day,
  type Floor,
  floorPath,
  type OurRoom,
  type OwnPerson,
  type Room,
  type Screen,
  useFloorLive,
} from "@/components/floor/data";
import { DayLine } from "@/components/floor/day";
import { AgentMark, PersonMark } from "@/components/floor/marks";
import { Fresh, lineOf } from "@/components/floor/parts";
import { easyYes, RoomView, SideBlock } from "@/components/floor/room";
import { Screens } from "@/components/floor/screens";
import { Loaded, useParam } from "@/components/kit";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/panelo/ui/popover";
import { CardHere, Cost, useCard } from "@/components/review";
import { Button, PageHeader, Segmented, Sheet } from "@/components/ui";
import { areaPath, recordPath } from "@/hubs/registry";
import { cn } from "@/lib/cn";
import { formatNumber } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import { useBid, useMe } from "@/lib/queries";
import { OurBoard } from "./ours";
import { YesToAll } from "./yes";

export function Page() {
  const { id } = useParams({ strict: false }) as { id?: string };
  const [card, setCard] = useParam("card");
  const bid = useBid();
  const open = useCard(bid, card);
  return (
    <>
      {id === "projectx" ? (
        <Ours bid={bid} onCard={setCard} />
      ) : id ? (
        <Department key={id} bid={bid} module={id} onCard={setCard} />
      ) : (
        <Everyone bid={bid} onCard={setCard} />
      )}
      <Sheet open={!!card} onOpenChange={(o) => (o ? null : setCard(null))} title={open?.title ?? "What it needs"}>
        {card ? <DecisionPanel bid={bid} id={card} onClose={() => setCard(null)} /> : null}
      </Sheet>
    </>
  );
}

/** What a page of this area shows: the state of things, or the day by the hour. */
function useView(): [boolean, (first: string) => ReactNode] {
  const [view, setView] = useParam("view");
  const today = view === "day";
  const choose = (first: string) => (
    <Segmented
      value={today ? "day" : "now"}
      onChange={(v) => setView(v === "day" ? "day" : null)}
      options={[
        { value: "now", label: first },
        { value: "day", label: "Today" },
      ]}
    />
  );
  return [today, choose];
}

/** The day by the hour: every department and person, or the agents of one department. */
function Today({ bid, module, onCard }: { bid: string; module?: string; onCard: (id: string) => void }) {
  const day = useFloorLive<Day>(bid, floorPath(bid, `/day${module ? `?module=${module}` : ""}`));
  const navigate = useNavigate();
  return (
    <Loaded query={day} rows={5}>
      {(d) => (
        <DayLine
          day={d}
          to={(lane) =>
            lane.kind === "department"
              ? `/b/${bid}/live/${lane.key}?view=day`
              : lane.kind === "projectx"
                ? `/b/${bid}/live/projectx`
                : lane.kind === "meetings"
                  ? areaPath(bid, "calendar")
                  : null
          }
          opens={(i) => {
            if (i.decision_id) return () => onCard(i.decision_id as string);
            const to = i.ref ? recordPath(bid, i.ref.kind, i.ref.id) : null;
            return to ? () => navigate({ to: to as string }) : null;
          }}
        />
      )}
    </Loaded>
  );
}

function Everyone({ bid, onCard }: { bid: string; onCard: (id: string) => void }) {
  const floor = useFloorLive<Floor>(bid, floorPath(bid));
  const [today, choose] = useView();
  return (
    <div>
      <PageHeader
        title="Live"
        subtitle="Everyone who works for you, and what they are doing right now. Open a department to watch its work move."
        actions={
          <>
            {choose("Everyone")}
            {floor.data?.counts.needs_you ? (
              <Link to={`/b/${bid}/decisions` as string} tabIndex={-1}>
                <Button className="bg-tone-yellow-bg text-tone-yellow-fg ring-tone-yellow-border hover:bg-tone-yellow-bg/70">
                  {formatNumber(floor.data.counts.needs_you)}{" "}
                  {floor.data.counts.needs_you === 1 ? "waits for you" : "wait for you"}
                  <ArrowRight aria-hidden className="size-4 rtl:rotate-180" />
                </Button>
              </Link>
            ) : null}
          </>
        }
      />
      {today ? (
        <Today bid={bid} onCard={onCard} />
      ) : (
        <Loaded query={floor} rows={5}>
          {(f) => (
            <OrgChart
              floor={f}
              room={(key) => `/b/${bid}/live/${key}`}
              ours={`/b/${bid}/live/projectx`}
              top={<Top bid={bid} floor={f} />}
            />
          )}
        </Loaded>
      )}
    </div>
  );
}

/** The top of the chart: the owner and their own people, with the assistant beside them. */
function Top({ bid, floor }: { bid: string; floor: Floor }) {
  const me = useMe().data;
  const [first, ...others] = [...floor.team].sort(
    (a, b) => Number(b.role === "owner") - Number(a.role === "owner") || Number(b.here) - Number(a.here),
  );
  const help = floor.assistant?.agents.find((a) => a.key === "assistant");
  return (
    <div
      className={cn(
        "mx-auto grid gap-px overflow-hidden rounded-xl bg-border ring-1 ring-border",
        // Someone let into one department only has no assistant for the whole business beside them.
        floor.assistant ? "max-w-3xl sm:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]" : "max-w-md",
      )}
    >
      <div className="space-y-3 bg-card p-4">
        {first ? (
          <div className="flex items-center gap-3">
            <PersonMark name={first.name} here={first.here} size={40} />
            <span className="min-w-0 flex-1">
              <span className="flex items-center gap-1.5 text-sm font-semibold">
                <span className="truncate">{first.name}</span>
                {first.role === "owner" ? <Crown aria-hidden className="size-3.5 shrink-0 text-warning" /> : null}
              </span>
              <span className="block truncate text-[13px] text-muted-foreground">
                {first.id === me?.user?.id ? "You, the owner of it all" : "The owner"}
              </span>
            </span>
          </div>
        ) : null}
        {floor.first ? (
          <Link
            to={`/b/${bid}/decisions/${floor.first.decision_id}` as string}
            className="block rounded-lg bg-tone-yellow-bg px-3 py-2 text-[13px] leading-[18px] text-tone-yellow-fg ring-1 ring-tone-yellow-border transition-shadow hover:shadow-sm"
          >
            <span className="font-medium">First on your list: </span>
            <Fresh words={floor.first.title} />
          </Link>
        ) : (
          <p className="text-[13px] text-muted-foreground">Nothing waits for you.</p>
        )}
        {others.length ? <Team people={others} /> : null}
      </div>
      {floor.assistant ? (
        <Link
          to={`/b/${bid}/live/${floor.assistant.key}` as string}
          className="group block bg-card p-4 transition-colors hover:bg-muted/50"
        >
          <span className="flex items-center gap-3">
            <AgentMark agent="assistant" size={40} />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-semibold">{floor.assistant.name}</span>
              <span className="block truncate text-[13px] text-muted-foreground">
                {help ? <Fresh words={lineOf(help)} /> : "Runs the day with you"}
              </span>
            </span>
          </span>
          <span className="mt-3 block space-y-2">
            {floor.assistant.agents
              .filter((a) => a.key !== "assistant")
              .slice(0, 3)
              .map((a) => (
                <span key={a.key} className="flex items-center gap-2.5">
                  <AgentMark agent={a.key} state={a.state} size={24} />
                  <span className="shrink-0 text-[13px] font-medium">{a.title}</span>
                  <span className="min-w-0 truncate text-[12.5px] text-muted-foreground">
                    <Fresh words={lineOf(a)} />
                  </span>
                </span>
              ))}
          </span>
        </Link>
      ) : null}
    </div>
  );
}

/** The rest of the business's own people: faces in a row, and what each is on when asked. */
function Team({ people }: { people: OwnPerson[] }) {
  const here = people.filter((p) => p.here).length;
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="-mx-1.5 flex min-h-9 w-fit items-center gap-2.5 rounded-lg px-1.5 py-1 text-[13px] text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          <span className="flex -space-x-1.5">
            {people.slice(0, 5).map((p) => (
              <span key={p.id} className="rounded-full ring-2 ring-card">
                <PersonMark name={p.name} here={p.here} size={26} />
              </span>
            ))}
          </span>
          Your team of {formatNumber(people.length)}
          {here ? `, ${formatNumber(here)} here now` : ""}
        </button>
      </PopoverTrigger>
      <PopoverContent aria-label="Your team" align="start" className="max-h-80 w-80 space-y-3 overflow-y-auto p-4">
        {people.map((p) => (
          <OwnRow key={p.id} p={p} />
        ))}
      </PopoverContent>
    </Popover>
  );
}

function Department({ bid, module, onCard }: { bid: string; module: string; onCard: (id: string) => void }) {
  const room = useFloorLive<Room>(bid, floorPath(bid, `/${module}`));
  const screens = useFloorLive<{ items: Screen[] }>(bid, floorPath(bid, `/${module}/screens`));
  const navigate = useNavigate();
  const [today, choose] = useView();
  const looking = useMe().data?.businesses.find((b) => b.id === bid)?.role === "viewer";
  const place = (ref: { kind: string; id: string } | null | undefined) =>
    ref ? recordPath(bid, ref.kind, ref.id) : null;
  const opens: Opens = (c) => {
    if (c.decision_id) return { onClick: () => onCard(c.decision_id as string) };
    const to = place(c.ref);
    return to ? { to } : null;
  };
  // Review it, send it or always send it, on the card itself.
  const ways: Ways = (c) =>
    c.decision_id && c.can_send && !looking ? (
      <CardHere bid={bid} id={c.decision_id} onReview={() => onCard(c.decision_id as string)} />
    ) : null;
  return (
    <Loaded query={room} rows={5}>
      {(r) => {
        const easy = looking ? [] : easyYes(r.columns.needs_you);
        return (
          <RoomView
            room={r}
            back={{
              to: `${areaPath(bid, "live")}${today ? "?view=day" : ""}`,
              label: today ? "Everyone's day" : "Everyone",
            }}
            opens={opens}
            ways={ways}
            cost={looking ? null : <Cost bid={bid} />}
            rest={`/b/${bid}/decisions`}
            aside={<ItsPages bid={bid} module={module} />}
            today={today ? <Today bid={bid} module={module} onCard={onCard} /> : null}
            actions={
              <>
                {choose("Board")}
                {easy.length > 1 ? <YesToAll bid={bid} cards={easy} waiting={r.totals.needs_you} /> : null}
              </>
            }
          >
            <Screens
              items={screens.data?.items ?? []}
              onOpen={(s) => {
                if (s.decision_id) return () => onCard(s.decision_id as string);
                const to = place(s.ref);
                return to ? () => navigate({ to: to as string }) : null;
              }}
            />
          </RoomView>
        );
      }}
    </Loaded>
  );
}

/** The pages this department's records live on, for when the board is not enough. */
function ItsPages({ bid, module }: { bid: string; module: string }) {
  const business = useMe().data?.businesses.find((b) => b.id === bid);
  const mine = visibleAreas(business);
  const areas = mine.some((a) => a.area === module)
    ? mine.filter((a) => a.area === module)
    : areasOfDepartment(module, mine);
  if (!areas.length) return null;
  return (
    <SideBlock title="Its pages">
      <ul className="-mx-1.5">
        {areas.map((a) => (
          <li key={a.id}>
            <Link
              to={areaPath(bid, a.id) as string}
              className="flex min-h-8 items-center gap-2.5 rounded-lg px-1.5 text-[13px] font-medium transition-colors hover:bg-muted pointer-coarse:min-h-11"
            >
              <a.icon aria-hidden className="mx-[5px] size-4 shrink-0 text-muted-foreground" />
              {a.title}
            </Link>
          </li>
        ))}
      </ul>
    </SideBlock>
  );
}

function Ours({ bid, onCard }: { bid: string; onCard: (id: string) => void }) {
  const room = useFloorLive<OurRoom>(bid, floorPath(bid, "/projectx"));
  return (
    <Loaded query={room} rows={5}>
      {(r) => <OurBoard bid={bid} room={r} onCard={onCard} />}
    </Loaded>
  );
}
