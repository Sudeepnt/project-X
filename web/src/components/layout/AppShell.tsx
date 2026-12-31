/**
 * The frame around every client page. The menu is deliberately short: the ask box, the cockpit, who is doing what
 * right now, what waits for a yes and "Everything", plus the few areas a person pinned and the one that is open.
 * Every other area is one step away through Everything, search (Ctrl or Cmd + K) and the links on the cockpit. On a
 * phone the same ones sit in a bar at the bottom. All of it is drawn from the registry of areas: a new hub needs no line here.
 */

import { Link, Outlet, useNavigate, useParams, useRouterState } from "@tanstack/react-router";
import { Command } from "cmdk";
import {
  Activity,
  Bell,
  CheckCircle2,
  ChevronsUpDown,
  LayoutGrid,
  type LucideIcon,
  Plus,
  Search,
  Shapes,
  SlidersHorizontal,
  Sparkles,
  Wand2,
} from "lucide-react";
import { Fragment, useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { AskSheet } from "@/cockpit/AskBox";
import { target } from "@/cockpit/go";
import { NotYours } from "@/cockpit/Lost";
import { usePins } from "@/cockpit/pins";
import { matchScore, placesOf, visibleAreas } from "@/cockpit/places";
import { floorPath, type Pulse } from "@/components/floor/data";
import { HiddenTabs } from "@/components/kit";
import { ownPath, useOwnMap } from "@/components/own/data";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/panelo/ui/popover";
import { CardHere, useCard } from "@/components/review";
import { Badge, Kbd, Meter } from "@/components/ui";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { AREAS, areaById, areaPath, recordPath } from "@/hubs/registry";
import type { HubMeta } from "@/hubs/types";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatNumber, formatPercent, sentence, timeAgo } from "@/lib/format";
import { bpath, gpath, useAction, useApi, useMe } from "@/lib/queries";
import type { Goal, Notification } from "@/lib/types";
import { PersonMenu } from "./person";
import {
  besidePanel,
  IconButton,
  MainAction,
  Mark,
  PageSheet,
  SearchField,
  SideCard,
  SideLabel,
  SidePanel,
  SideRow,
  SideTree,
  useFolded,
  useIsFolded,
  Wordmark,
} from "./side";

const countPath = (bid: string) => bpath(bid, "/decisions/count");

/** How many things wait in another business of the same person; asked only while the list is open. */
function WaitingElsewhere({ id }: { id: string }) {
  const { data } = useApi<{ pending: number }>(countPath(id));
  const n = data?.pending;
  if (!n) return null;
  return <Badge tone="warning">{formatNumber(n)} waiting</Badge>;
}

function BusinessSwitcher({ bid, waiting, compact }: { bid: string; waiting: number; compact?: boolean }) {
  const { data } = useMe();
  const navigate = useNavigate();
  const folded = useIsFolded();
  const current = data?.businesses.find((b) => b.id === bid);
  return (
    <Menu>
      <MenuTrigger
        aria-label={current ? `${current.name}: switch business` : "Switch business"}
        title={current?.name}
        className={cn(
          "flex min-w-0 items-center gap-2.5 rounded-lg p-1 text-start transition-colors hover:bg-muted data-open:bg-muted",
          compact ? "max-w-full pe-2" : folded ? "" : "w-full pe-2",
        )}
      >
        <Mark>{current?.name.slice(0, 1).toUpperCase() ?? "·"}</Mark>
        {folded ? null : (
          <>
            <Wordmark
              name={current?.name ?? "Business"}
              note={current?.practice_mode ? "Practice mode" : undefined}
              line={compact}
            />
            <ChevronsUpDown className="size-4 shrink-0 text-muted-foreground" aria-hidden />
          </>
        )}
      </MenuTrigger>
      <MenuContent align="start" sideOffset={6} className="min-w-60">
        <MenuLabel>Your businesses</MenuLabel>
        {data?.businesses.map((b) => (
          <MenuItem
            key={b.id}
            onSelect={() => navigate({ to: "/b/$bid/today", params: { bid: b.id } })}
            className={cn("justify-between gap-4", b.id === bid && "font-medium")}
          >
            <span className="min-w-0 truncate">{b.name}</span>
            {b.id === bid ? (
              waiting ? (
                <Badge tone="warning">{formatNumber(waiting)} waiting</Badge>
              ) : null
            ) : (
              <WaitingElsewhere id={b.id} />
            )}
          </MenuItem>
        ))}
        <MenuSeparator />
        <MenuItem onSelect={() => navigate({ to: "/onboarding" })}>
          <Plus aria-hidden /> New business
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}

/** Where a notification leads: the record it names when it names one, else the address it carries. */
function notificationTarget(bid: string, n: Notification): string | null {
  const named = n as Notification & { subject_kind?: string | null; subject_id?: string | null };
  const record = named.subject_kind && named.subject_id ? recordPath(bid, named.subject_kind, named.subject_id) : null;
  return record ?? (n.link ? `/b/${bid}${n.link}` : null);
}

/** The card a notice is about, when it is about one. */
const cardOf = (n: Notification) => /^\/decisions\/([0-9a-f-]{36})/.exec(n.link ?? "")?.[1] ?? null;

/** While that card still waits for them, the choices stand under the notice. */
function NoticeWays({ bid, id, onReview }: { bid: string; id: string | null; onReview: () => void }) {
  const d = useCard(bid, id);
  if (d?.status !== "pending" || d.review?.with === "projectx") return null;
  return <CardHere bid={bid} d={d} onReview={onReview} className="ps-[22px] pe-2 pb-2" />;
}

function Notifications({ bid, framed }: { bid: string; framed?: boolean }) {
  const { data } = useApi<{ items: Notification[]; unread: number }>(bpath(bid, "/notifications"), {
    refetchInterval: 30_000,
  });
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const markRead = useAction(() => api.post(bpath(bid, "/notifications/read"), {}), {
    invalidate: [bpath(bid, "/notifications")],
  });
  return (
    <Popover
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o && data?.unread) markRead.mutate();
      }}
    >
      <PopoverTrigger asChild>
        <IconButton
          framed={framed}
          className={framed ? "size-9" : undefined}
          label={data?.unread ? "Notifications, some unread" : "Notifications"}
        >
          <Bell className="size-[18px]" aria-hidden />
          {data?.unread ? (
            <span className="absolute end-2 top-2 size-2 rounded-full bg-destructive-solid ring-2 ring-sidebar" />
          ) : null}
        </IconButton>
      </PopoverTrigger>
      <PopoverContent
        aria-label="Notifications"
        align={framed ? "start" : "end"}
        sideOffset={8}
        className="max-h-[70vh] w-[min(380px,calc(100vw-24px))] overflow-y-auto rounded-xl p-1.5 shadow-lg"
      >
        <h2 className="px-2.5 pt-2 pb-2 text-sm font-semibold">Notifications</h2>
        {!data?.items.length ? (
          <p className="px-2.5 py-6 text-center text-[13px] text-muted-foreground">You're all caught up.</p>
        ) : null}
        {data?.items.map((n) => {
          const to = notificationTarget(bid, n);
          const go = () => {
            if (!to) return;
            setOpen(false);
            if (data?.unread) markRead.mutate();
            navigate(target(to) as never);
          };
          // A short notice says the same in its title and its first line: once is enough.
          const more = n.body?.startsWith(n.title) ? n.body.slice(n.title.length).trim() : n.body;
          return (
            <Fragment key={n.id}>
              <button
                type="button"
                disabled={!to}
                onClick={go}
                className="block w-full rounded-lg px-2.5 py-2 text-start enabled:hover:bg-muted"
              >
                <div className="flex items-start gap-2">
                  {!n.read ? (
                    <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-brand">
                      <span className="sr-only">Unread</span>
                    </span>
                  ) : (
                    <span className="w-1.5 shrink-0" />
                  )}
                  <div className="min-w-0">
                    <div className="text-[13px] font-medium leading-snug">{n.title}</div>
                    {more ? <div className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">{more}</div> : null}
                    <div className="mt-0.5 text-xs text-muted-foreground">{timeAgo(n.created_at)}</div>
                  </div>
                </div>
              </button>
              <NoticeWays bid={bid} id={cardOf(n)} onReview={go} />
            </Fragment>
          );
        })}
      </PopoverContent>
    </Popover>
  );
}

const groupHeading =
  "[&_[cmdk-group-heading]]:eyebrow [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1.5 [&_[cmdk-group-heading]]:text-muted-foreground";
const commandItem =
  "flex min-h-10 cursor-default items-center gap-3 rounded-lg px-2.5 py-2 text-sm font-medium text-foreground data-[selected=true]:bg-accent";

/** Search: every area and every tab by its plain name and other words, a few things to do, and the ask box. */
function CommandMenu({
  bid,
  areas,
  open,
  setOpen,
  onAsk,
}: {
  bid: string;
  areas: HubMeta[];
  open: boolean;
  setOpen: (o: boolean) => void;
  onAsk: (text: string) => void;
}) {
  const navigate = useNavigate();
  const [typed, setTyped] = useState("");
  const places = useMemo(() => placesOf(areas), [areas]);
  const go = (href: string) => {
    setOpen(false);
    navigate(target(href) as never);
  };
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.key === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        setOpen(!open);
      }
    };
    document.addEventListener("keydown", down);
    return () => document.removeEventListener("keydown", down);
  }, [open, setOpen]);
  useEffect(() => {
    if (!open) setTyped("");
  }, [open]);
  // The best match is on top, so that is where the list starts after every letter.
  const list = useRef<HTMLDivElement>(null);
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs once per change of the words
  useEffect(() => {
    const t = setTimeout(() => list.current?.scrollTo({ top: 0 }), 30);
    return () => clearTimeout(t);
  }, [typed]);
  const asking = typed.trim();
  const map = useOwnMap(bid).data;
  const looked = useDeferredValue(asking);
  const own = useApi<{ items: { id: string; one: string; name: string }[] }>(
    open && map?.kinds.length && looked.length >= 2
      ? bpath(bid, `/map/search?q=${encodeURIComponent(looked.slice(0, 200))}`)
      : null,
    { keep: true },
  ).data?.items;
  // The group is kept for what the server found, so which kinds fit the words is worked out here.
  const ownKinds = asking ? (map?.kinds.filter((k) => matchScore(k.many, asking, [k.title]) > 0) ?? []) : [];
  return (
    <Command.Dialog
      open={open}
      onOpenChange={setOpen}
      label="Search"
      filter={matchScore}
      overlayClassName="fixed inset-0 z-50 bg-black/25 backdrop-blur-[2px] dark:bg-black/50 animate-in"
      contentClassName="fixed top-[12vh] left-1/2 z-50 w-[min(640px,calc(100vw-24px))] -translate-x-1/2 overflow-hidden rounded-2xl bg-popover shadow-lg ring-1 ring-border"
    >
      <div className="flex items-center gap-2 px-4 hairline-b">
        <Search className="size-4 text-muted-foreground" aria-hidden />
        <Command.Input
          autoFocus
          value={typed}
          onValueChange={setTyped}
          placeholder="Find an area, a tab, or ask for anything"
          className="h-14 min-w-0 flex-1 bg-transparent text-[16px] placeholder:text-muted-foreground focus-visible:outline-none!"
        />
        <Kbd>esc</Kbd>
      </div>
      <Command.List ref={list} className="max-h-[56vh] overflow-y-auto p-2">
        <Command.Group heading="Go to" className={groupHeading}>
          {[
            { key: "today", label: "Home", words: ["cockpit", "today", "dashboard", "start"], icon: LayoutGrid },
            { key: "everything", label: "Everything", words: ["all areas", "menu", "launcher"], icon: Shapes },
          ].map((c) => (
            <Command.Item
              key={c.key}
              value={c.label}
              keywords={c.words}
              onSelect={() => go(`/b/${bid}/${c.key}`)}
              className={commandItem}
            >
              <c.icon className="size-[18px] text-muted-foreground" aria-hidden />
              {c.label}
            </Command.Item>
          ))}
          {places
            // Tabs only once something is typed: the first list stays short.
            .filter((p) => !p.tab || asking)
            .map((p) => {
              const Icon = p.area.icon;
              return (
                <Command.Item
                  key={p.key}
                  value={p.label}
                  keywords={[...(p.tab?.keywords ?? []), ...(p.area.keywords ?? [])]}
                  onSelect={() => go(p.path(bid))}
                  className={commandItem}
                >
                  <Icon className="size-[18px] shrink-0 text-muted-foreground" aria-hidden />
                  <span className="min-w-0 truncate">{p.label}</span>
                </Command.Item>
              );
            })}
        </Command.Group>
        {ownKinds.length || (asking && own?.length) ? (
          <Command.Group heading="Your own records" className={groupHeading} forceMount={!!own?.length}>
            {ownKinds.map((k) => (
              <Command.Item
                key={k.key}
                value={k.many}
                keywords={[k.title]}
                onSelect={() => go(`${ownPath(bid)}?kind=${k.key}`)}
                className={commandItem}
              >
                <Shapes className="size-[18px] shrink-0 text-muted-foreground" aria-hidden />
                <span className="min-w-0 truncate">{k.many}</span>
              </Command.Item>
            ))}
            {asking.length >= 2
              ? own?.map((r) => (
                  <Command.Item
                    key={r.id}
                    forceMount
                    value={`${r.name} ${r.id}`}
                    onSelect={() => go(ownPath(bid, r.id))}
                    className={commandItem}
                  >
                    <Shapes className="size-[18px] shrink-0 text-muted-foreground" aria-hidden />
                    <span className="min-w-0 truncate">{r.name}</span>
                    <span className="ms-auto shrink-0 text-[13px] font-normal text-muted-foreground">{r.one}</span>
                  </Command.Item>
                ))
              : null}
          </Command.Group>
        ) : null}
        <Command.Group heading="Do" className={groupHeading}>
          {[
            ["goals/new", "Set a new goal"],
            ["campaigns?tab=library", "Start a campaign"],
            ["content?new=1", "Write a post"],
            ["audience?new=1", "Add a contact"],
            ["channels", "Connect a channel"],
          ].map(([to, label]) => (
            <Command.Item key={to} onSelect={() => go(`/b/${bid}/${to}`)} className={commandItem}>
              <Wand2 className="size-[18px] text-muted-foreground" aria-hidden />
              {label}
            </Command.Item>
          ))}
        </Command.Group>
        {asking.length >= 3 ? (
          <Command.Group heading="Ask" className={groupHeading} forceMount>
            <Command.Item
              forceMount
              value={`ask ${asking}`}
              onSelect={() => {
                setOpen(false);
                onAsk(asking);
              }}
              className={commandItem}
            >
              <Sparkles className="size-[18px] shrink-0 text-link" aria-hidden />
              <span className="min-w-0 truncate">Ask: “{asking}”</span>
            </Command.Item>
          </Command.Group>
        ) : null}
      </Command.List>
    </Command.Dialog>
  );
}

const barItem = (active: boolean) =>
  cn(
    "relative flex h-[60px] flex-col items-center justify-center gap-0.5 text-xs font-medium",
    active ? "text-foreground" : "text-muted-foreground",
  );
/** The open one stands on a grey pill, so it is not told by colour alone. */
const barIcon = (active: boolean) =>
  cn("relative flex h-7 w-12 items-center justify-center rounded-full", active && "bg-accent");

function BarLink({
  bid,
  id,
  label,
  icon: Icon,
  active,
  count,
}: {
  bid: string;
  id: string;
  label: string;
  icon: LucideIcon;
  active: boolean;
  count?: number;
}) {
  return (
    <Link to={`/b/${bid}/${id}` as string} aria-current={active ? "page" : undefined} className={barItem(active)}>
      <span className={barIcon(active)}>
        <Icon className="size-[21px]" aria-hidden />
        {count ? (
          <span className="absolute -top-1 start-7 min-w-[18px] rounded-full bg-destructive-solid px-1 text-center text-xs leading-[18px] font-semibold text-white tabular">
            {count > 99 ? "99+" : count}
            <span className="sr-only"> waiting</span>
          </span>
        ) : null}
      </span>
      {label}
    </Link>
  );
}

const PACE: Record<string, "good" | "warning" | "critical"> = {
  ahead: "good",
  on_track: "good",
  behind: "warning",
  at_risk: "critical",
};

/** The main goal, always in sight: how far, how much is left, and whether it is on the way. */
function GoalCard({ bid }: { bid: string }) {
  const goals = useApi<{ active: Goal | null }>(gpath(bid, "/goals"));
  const goal = goals.data?.active;
  if (!goal?.target_value) return null;
  const share = Math.min(goal.current_value / goal.target_value, 1);
  const pace = goal.pace?.status;
  return (
    <SideCard to={`/b/${bid}/goals/${goal.id}`} label={`Main goal: ${goal.title}`}>
      <span className="flex items-center justify-between gap-2">
        <span className="eyebrow text-muted-foreground">Main goal</span>
        {pace ? <Badge tone={PACE[pace] ?? "neutral"}>{sentence(pace)}</Badge> : null}
      </span>
      <span className="mt-1.5 mb-2 flex items-baseline gap-1.5">
        <span className="text-lg leading-none font-semibold tracking-[-0.02em] tabular">
          {formatNumber(goal.current_value)}
        </span>
        <span className="min-w-0 flex-1 truncate text-[13px] text-muted-foreground">
          of {formatNumber(goal.target_value)}
        </span>
        <span className="text-xs text-muted-foreground tabular">{formatPercent(share, share < 0.1 ? 1 : 0)}</span>
      </span>
      <Meter value={share} label={goal.metric_label} />
    </SideCard>
  );
}

export function AppShell() {
  const { bid } = useParams({ strict: false }) as { bid: string };
  const { data: me } = useMe();
  const { data: pending } = useApi<{ pending: number }>(countPath(bid), { refetchInterval: 30_000 });
  const path = useRouterState({ select: (s) => s.location.pathname });
  const [commandOpen, setCommandOpen] = useState(false);
  const [ask, setAsk] = useState<{ open: boolean; draft?: { text: string; n: number; send?: boolean } }>({
    open: false,
  });
  const { pins } = usePins();
  const business = me?.businesses.find((b) => b.id === bid);
  const areas = useMemo(() => visibleAreas(business, AREAS), [business]);
  // Someone let into some departments only: no asking about the whole business, no settings.
  const whole = !business?.areas?.length;
  const here = areaById(path.split("/")[3] ?? "");
  // Tabs of this area the person may not open: the page leaves them out.
  const hidden = useMemo(() => {
    const mine = areas.find((a) => a.id === here?.id)?.tabs;
    return (mine && here?.tabs.filter((t) => !mine.includes(t)).map((t) => t.id)) || [];
  }, [areas, here]);
  const closed = !whole && !!here && !areas.some((a) => a.id === here.id);
  const pinned = pins.map((id) => areas.find((a) => a.id === id)).filter((a): a is HubMeta => !!a);
  const waiting = pending?.pending ?? 0;
  const waitingText = waiting ? formatNumber(waiting) : null;
  const at = (id: string) => path === `/b/${bid}/${id}` || path.startsWith(`/b/${bid}/${id}/`);
  const askPage = areaById("ask");
  const openAsk = (text?: string) => {
    // Home has the box on the page already: go to it instead of opening a second one over it.
    const box = text ? null : document.querySelector<HTMLInputElement>("main [data-ask]");
    if (box) box.focus();
    else setAsk({ open: true, draft: text ? { text, n: Date.now(), send: true } : undefined });
  };

  const map = at("village") && !closed;
  // Live is a board: like a map it needs the room, so the panel beside it starts folded too.
  const live = at("live") && !closed;
  const [folded, setFolded] = useFolded(map || live);
  const running = useApi<Pulse>(floorPath(bid, "/pulse"), { refetchInterval: 12_000 }).data?.running ?? 0;
  const search = useRouterState({ select: (s) => s.location.search as Record<string, unknown> });
  const toggleAsk = useRef(() => {});
  toggleAsk.current = () => (ask.open ? setAsk({ open: false }) : openAsk());
  useEffect(() => {
    if (!whole) return;
    const down = (e: KeyboardEvent) => {
      if (e.key !== "j" || !(e.metaKey || e.ctrlKey)) return;
      e.preventDefault();
      toggleAsk.current();
    };
    document.addEventListener("keydown", down);
    return () => document.removeEventListener("keydown", down);
  }, [whole]);

  /** The open area's own parts, as a tree under its row. */
  const tree = (a: HubMeta) => {
    const tabs = areas.find((x) => x.id === a.id)?.tabs ?? [];
    const plain = path.split("/").length <= 4;
    const asked = tabs.find((t) => search[t.param ?? "tab"] === t.id);
    return (
      <SideTree
        items={tabs.map((t, i) => ({
          key: t.id,
          label: t.label,
          to: areaPath(bid, a.id, t),
          active: asked ? asked.id === t.id : plain && i === 0,
        }))}
      />
    );
  };
  const areaRow = (a: HubMeta) => (
    <Fragment key={a.id}>
      <SideRow to={`/b/${bid}/${a.id}`} label={a.title} icon={a.icon} active={at(a.id)} />
      {at(a.id) ? tree(a) : null}
    </Fragment>
  );
  // An area that is open but not pinned still shows where the person is.
  const visiting =
    here && !closed && here.id !== "decisions" && here.id !== "live" && !pinned.some((a) => a.id === here.id)
      ? here
      : null;

  return (
    <div className="min-h-dvh bg-background">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:start-2 focus:z-50 focus:rounded-lg focus:bg-popover focus:px-3 focus:py-2 focus:text-sm focus:shadow-lg"
      >
        Skip to the page
      </a>
      <SidePanel
        label="Main"
        folded={folded}
        onFold={setFolded}
        head={<BusinessSwitcher bid={bid} waiting={waiting} />}
        card={areas.some((a) => a.id === "goals") && !at("today") && !at("goals") ? <GoalCard bid={bid} /> : null}
        foot={
          <div className={cn("flex items-center gap-1", folded && "flex-col")}>
            <PersonMenu bid={bid} note={sentence(business?.role ?? "")} />
            {whole ? (
              <Link
                to={`/b/${bid}/settings` as string}
                aria-label="Settings"
                title="Settings"
                aria-current={at("settings") ? "page" : undefined}
                className={cn(
                  "flex size-8 shrink-0 items-center justify-center rounded-lg transition-colors pointer-coarse:size-11",
                  at("settings")
                    ? "bg-card text-foreground shadow-xs ring-1 ring-border"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground",
                )}
              >
                <SlidersHorizontal className="size-4" aria-hidden />
              </Link>
            ) : null}
          </div>
        }
      >
        <div className={cn("mb-2 flex items-center gap-1.5", folded && "flex-col")}>
          {folded ? (
            <IconButton label="Search" onClick={() => setCommandOpen(true)}>
              <Search className="size-[18px]" aria-hidden />
            </IconButton>
          ) : (
            <SearchField label="Search" keys="⌘K" onClick={() => setCommandOpen(true)} />
          )}
          <Notifications bid={bid} framed />
        </div>
        {whole ? (
          <MainAction
            icon={<Sparkles className="size-4 shrink-0" aria-hidden />}
            label="Ask anything"
            keys="⌘J"
            onClick={() => openAsk()}
          />
        ) : null}
        <SideRow to={`/b/${bid}/today`} label="Home" icon={LayoutGrid} active={at("today")} />
        <SideRow
          to={`/b/${bid}/live`}
          label="Live"
          icon={Activity}
          alive={running ? `${formatNumber(running)} working` : null}
          active={at("live")}
        />
        <SideRow
          to={`/b/${bid}/decisions`}
          label="Waiting for you"
          icon={CheckCircle2}
          count={waitingText}
          strong
          active={at("decisions")}
        />
        <SideRow to={`/b/${bid}/everything`} label="Everything" icon={Shapes} active={at("everything")} />
        <SideLabel
          action={
            folded ? null : (
              <Link
                to={`/b/${bid}/everything` as string}
                aria-label="Choose what to pin"
                title="Choose what to pin"
                className="relative flex size-6 items-center justify-center rounded-md text-muted-foreground after:absolute after:-inset-1.5 hover:bg-muted hover:text-foreground"
              >
                <Plus className="size-4" aria-hidden />
              </Link>
            )
          }
        >
          Pinned
        </SideLabel>
        {pinned.map(areaRow)}
        {pinned.length || folded ? null : (
          <p className="px-2 text-[13px] leading-normal text-muted-foreground">
            Star the areas you use in{" "}
            <Link to={`/b/${bid}/everything` as string} className="font-medium text-link">
              Everything
            </Link>{" "}
            and they stay here.
          </p>
        )}
        {visiting ? (
          <>
            <SideLabel>Open now</SideLabel>
            {areaRow(visiting)}
          </>
        ) : null}
      </SidePanel>
      <div className={cn("transition-[padding] duration-200", besidePanel(folded))}>
        <PageSheet folded={folded} />
        <header className="glass sticky top-0 z-20 flex h-14 items-center gap-1 px-2 hairline-b lg:hidden">
          <div className="min-w-0 shrink">
            <BusinessSwitcher bid={bid} waiting={waiting} compact />
          </div>
          <div className="ms-auto flex shrink-0 items-center">
            <IconButton label="Search" onClick={() => setCommandOpen(true)}>
              <Search className="size-[19px]" aria-hidden />
            </IconButton>
            <Notifications bid={bid} />
            <PersonMenu bid={bid} side="bottom" compact />
          </div>
        </header>
        {map ? (
          // The village fills the window: a map in a box is no place to walk around in.
          <main id="main" className="h-[calc(100dvh-56px-60px-env(safe-area-inset-bottom))] lg:h-dvh lg:py-2 lg:pe-2">
            <div className="h-full overflow-hidden lg:rounded-2xl">
              <Outlet />
            </div>
          </main>
        ) : (
          <main
            id="main"
            className={cn(
              "mx-auto w-full animate-in px-4 pt-5 pb-28 sm:px-7 lg:pt-9 lg:pb-14",
              live ? "max-w-[1560px]" : "max-w-[1240px]",
            )}
            key={path}
          >
            {closed ? (
              <NotYours />
            ) : (
              <HiddenTabs.Provider value={hidden}>
                <Outlet />
              </HiddenTabs.Provider>
            )}
          </main>
        )}
      </div>

      {/* A phone: the same ones, under the thumb. */}
      <nav
        aria-label="Main, at the bottom"
        className="glass fixed inset-x-0 bottom-0 z-30 grid auto-cols-fr grid-flow-col pb-[env(safe-area-inset-bottom)] shadow-[inset_0_1px_0_var(--border)] lg:hidden"
      >
        <BarLink bid={bid} id="today" label="Home" icon={LayoutGrid} active={at("today")} />
        <BarLink bid={bid} id="live" label="Live" icon={Activity} active={at("live")} />
        <BarLink
          bid={bid}
          id="decisions"
          label="Waiting"
          icon={CheckCircle2}
          active={at("decisions")}
          count={waiting}
        />
        {whole ? (
          <button type="button" onClick={() => openAsk()} className={barItem(false)}>
            <span className={barIcon(false)}>
              <Sparkles className="size-[21px]" aria-hidden />
            </span>
            Ask
          </button>
        ) : null}
        <BarLink bid={bid} id="everything" label="Everything" icon={Shapes} active={at("everything")} />
      </nav>

      <CommandMenu bid={bid} areas={areas} open={commandOpen} setOpen={setCommandOpen} onAsk={openAsk} />
      <AskSheet
        bid={bid}
        open={ask.open}
        // Closing forgets the sentence that opened it, so opening again starts clean.
        onOpenChange={(o) => setAsk(o ? { ...ask, open: true } : { open: false })}
        draft={ask.draft}
        more={askPage ? { label: `Open ${askPage.title}`, to: `/b/${bid}/${askPage.id}` } : undefined}
      />
    </div>
  );
}
