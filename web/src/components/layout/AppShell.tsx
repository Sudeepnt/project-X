/**
 * The frame around every client page. The menu is deliberately short: the ask box, the cockpit, what waits for a yes
 * and "Everything", plus the few areas a person pinned and the one that is open. Every other area is one step away
 * through Everything, search (Ctrl or Cmd + K) and the links on the cockpit. On a phone the same four
 * sit in a bar at the bottom. All of it is drawn from the registry of areas: a new hub needs no line here.
 */
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import * as Popover from "@radix-ui/react-popover";
import { Link, Outlet, useNavigate, useParams, useRouterState } from "@tanstack/react-router";
import { Command } from "cmdk";
import {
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
import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { AskSheet } from "@/cockpit/AskBox";
import { target } from "@/cockpit/go";
import { NotYours } from "@/cockpit/Lost";
import { usePins } from "@/cockpit/pins";
import { matchScore, placesOf, visibleAreas } from "@/cockpit/places";
import { HiddenTabs } from "@/components/kit";
import { Badge, Kbd, Meter } from "@/components/ui";
import { AREAS, areaById, areaPath, recordPath } from "@/hubs/registry";
import type { HubMeta } from "@/hubs/types";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatNumber, formatPercent, sentence, timeAgo } from "@/lib/format";
import { bpath, gpath, useAction, useApi, useMe } from "@/lib/queries";
import type { Goal, Notification } from "@/lib/types";
import { menuItem, menuPanel, PersonMenu } from "./person";
import {
  besidePanel,
  IconButton,
  MainAction,
  Mark,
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
    <DropdownMenu.Root>
      <DropdownMenu.Trigger
        aria-label={current ? `${current.name}: switch business` : "Switch business"}
        title={current?.name}
        className={cn(
          "flex min-w-0 items-center gap-2.5 rounded-[13px] p-1 text-start transition-colors hover:bg-fill-2",
          compact ? "max-w-full pe-2" : folded ? "" : "w-full pe-2",
        )}
      >
        <Mark>{current?.name.slice(0, 1) ?? "·"}</Mark>
        {folded ? null : (
          <>
            <Wordmark
              name={current?.name ?? "Business"}
              small
              line={compact}
              note={current?.practice_mode ? "Practice mode" : undefined}
            />
            <ChevronsUpDown className="size-4 shrink-0 text-faint" aria-hidden />
          </>
        )}
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={6}
          className={cn(menuPanel, "max-w-[calc(100vw-24px)] min-w-60")}
        >
          <DropdownMenu.Label className="caps px-2.5 pt-2 pb-1.5 text-muted">Your businesses</DropdownMenu.Label>
          {data?.businesses.map((b) => (
            <DropdownMenu.Item
              key={b.id}
              onSelect={() => navigate({ to: "/b/$bid/today", params: { bid: b.id } })}
              className={cn(menuItem, "justify-between gap-4", b.id === bid && "font-semibold")}
            >
              <span className="min-w-0 truncate">{b.name}</span>
              {b.id === bid ? (
                waiting ? (
                  <Badge tone="warning">{formatNumber(waiting)} waiting</Badge>
                ) : null
              ) : (
                <WaitingElsewhere id={b.id} />
              )}
            </DropdownMenu.Item>
          ))}
          <DropdownMenu.Separator className="my-1 h-px bg-hairline" />
          <DropdownMenu.Item onSelect={() => navigate({ to: "/onboarding" })} className={menuItem}>
            <Plus className="size-[17px]" aria-hidden /> New business
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

/** Where a notification leads: the record it names when it names one, else the address it carries. */
function notificationTarget(bid: string, n: Notification): string | null {
  const named = n as Notification & { subject_kind?: string | null; subject_id?: string | null };
  const record = named.subject_kind && named.subject_id ? recordPath(bid, named.subject_kind, named.subject_id) : null;
  return record ?? (n.link ? `/b/${bid}${n.link}` : null);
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
    <Popover.Root
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o && data?.unread) markRead.mutate();
      }}
    >
      <Popover.Trigger asChild>
        <IconButton
          framed={framed}
          className={framed ? "size-10" : undefined}
          label={data?.unread ? "Notifications, some unread" : "Notifications"}
        >
          <Bell className="size-[18px]" aria-hidden />
          {data?.unread ? (
            <span className="absolute end-2 top-2 size-2 rounded-full bg-critical-fill ring-2 ring-[var(--panel)]" />
          ) : null}
        </IconButton>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          aria-label="Notifications"
          align={framed ? "start" : "end"}
          sideOffset={8}
          className="z-50 max-h-[70vh] w-[min(380px,calc(100vw-24px))] overflow-y-auto rounded-[18px] bg-elevated p-2 shadow-[var(--shadow-lg)] ring-1 ring-hairline animate-in"
        >
          <div className="caps px-2.5 pt-2 pb-2 text-muted">Notifications</div>
          {!data?.items.length ? (
            <p className="px-2.5 py-6 text-center text-[13px] text-muted">You're all caught up.</p>
          ) : null}
          {data?.items.map((n) => {
            const to = notificationTarget(bid, n);
            return (
              <button
                key={n.id}
                type="button"
                disabled={!to}
                onClick={() => {
                  if (!to) return;
                  setOpen(false);
                  if (data?.unread) markRead.mutate();
                  navigate(target(to) as never);
                }}
                className="block w-full rounded-[10px] px-2.5 py-2 text-start enabled:hover:bg-fill-2"
              >
                <div className="flex items-start gap-2">
                  {!n.read ? (
                    <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-accent-fill">
                      <span className="sr-only">Unread</span>
                    </span>
                  ) : (
                    <span className="w-1.5 shrink-0" />
                  )}
                  <div className="min-w-0">
                    <div className="text-[13px] font-medium leading-snug">{n.title}</div>
                    {n.body ? <div className="mt-0.5 line-clamp-2 text-[12px] text-muted">{n.body}</div> : null}
                    <div className="mt-0.5 text-[12px] text-faint">{timeAgo(n.created_at)}</div>
                  </div>
                </div>
              </button>
            );
          })}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

const groupHeading =
  "[&_[cmdk-group-heading]]:caps [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1.5 [&_[cmdk-group-heading]]:text-muted";
const commandItem =
  "flex min-h-10 cursor-default items-center gap-3 rounded-control px-2.5 py-2 text-[14.5px] font-medium text-text data-[selected=true]:bg-accent-soft";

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
  return (
    <Command.Dialog
      open={open}
      onOpenChange={setOpen}
      label="Search"
      filter={matchScore}
      overlayClassName="fixed inset-0 z-50 bg-[rgb(28_27_22/0.32)] backdrop-blur-[2px] animate-in"
      contentClassName="fixed top-[12vh] left-1/2 z-50 w-[min(640px,calc(100vw-24px))] -translate-x-1/2 overflow-hidden rounded-[20px] bg-elevated shadow-[var(--shadow-lg)] ring-1 ring-hairline"
    >
      <div className="flex items-center gap-2 px-4 hairline-b">
        <Search className="size-4 text-faint" aria-hidden />
        <Command.Input
          autoFocus
          value={typed}
          onValueChange={setTyped}
          placeholder="Find an area, a tab, or ask for anything"
          className="h-14 min-w-0 flex-1 bg-transparent text-[16px] placeholder:text-faint focus-visible:outline-none!"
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
              <c.icon className="size-[18px] text-muted" aria-hidden />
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
                  <Icon className="size-[18px] shrink-0 text-muted" aria-hidden />
                  <span className="min-w-0 truncate">{p.label}</span>
                </Command.Item>
              );
            })}
        </Command.Group>
        <Command.Group heading="Do" className={groupHeading}>
          {[
            ["goals/new", "Set a new goal"],
            ["campaigns?tab=library", "Start a campaign"],
            ["content?new=1", "Write a post"],
            ["audience?new=1", "Add a contact"],
            ["channels", "Connect a channel"],
          ].map(([to, label]) => (
            <Command.Item key={to} onSelect={() => go(`/b/${bid}/${to}`)} className={commandItem}>
              <Wand2 className="size-[18px] text-muted" aria-hidden />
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
              <Sparkles className="size-[18px] shrink-0 text-accent" aria-hidden />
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
    "relative flex h-[60px] flex-col items-center justify-center gap-0.5 text-[12px] font-medium",
    active ? "text-text" : "text-muted",
  );
/** The open one stands on a grey pill, so it is not told by colour alone. */
const barIcon = (active: boolean) =>
  cn("relative flex h-7 w-12 items-center justify-center rounded-full", active && "bg-accent-soft");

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
          <span className="absolute -top-1 start-7 min-w-[18px] rounded-full bg-critical-fill px-1 text-center text-[11.5px] leading-[18px] font-semibold text-white tabular">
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
        <span className="caps text-muted">Main goal</span>
        {pace ? <Badge tone={PACE[pace] ?? "neutral"}>{sentence(pace)}</Badge> : null}
      </span>
      <span className="mt-2 mb-2.5 flex items-baseline gap-1.5">
        <span className="text-[22px] leading-none font-semibold tracking-[-0.04em] tabular">
          {formatNumber(goal.current_value)}
        </span>
        <span className="min-w-0 flex-1 truncate text-[13px] text-muted">of {formatNumber(goal.target_value)}</span>
        <span className="font-mono text-[12.5px]">{formatPercent(share, share < 0.1 ? 1 : 0)}</span>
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
  const [folded, setFolded] = useFolded(map);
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
  const visiting = here && !closed && here.id !== "decisions" && !pinned.some((a) => a.id === here.id) ? here : null;

  return (
    <div className="min-h-dvh">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:start-2 focus:z-50 focus:rounded-control focus:bg-elevated focus:px-3 focus:py-2 focus:text-[14px] focus:shadow-[var(--shadow-lg)]"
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
                  "flex size-9 shrink-0 items-center justify-center rounded-control ring-1 ring-hairline ring-inset transition-colors",
                  at("settings")
                    ? "bg-accent-soft text-text"
                    : "bg-elevated text-text-2 hover:bg-fill-2 hover:text-text",
                )}
              >
                <SlidersHorizontal className="size-[17px]" aria-hidden />
              </Link>
            ) : null}
          </div>
        }
      >
        <div className={cn("mb-3 flex items-center gap-2", folded && "flex-col")}>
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
            icon={<Sparkles className="size-[18px] shrink-0" aria-hidden />}
            label="Ask anything"
            keys="⌘J"
            onClick={() => openAsk()}
          />
        ) : null}
        <SideRow to={`/b/${bid}/today`} label="Home" icon={LayoutGrid} active={at("today")} />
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
                className="flex size-8 items-center justify-center rounded-[9px] text-muted hover:bg-fill-2 hover:text-text"
              >
                <Plus className="size-[17px]" aria-hidden />
              </Link>
            )
          }
        >
          Pinned
        </SideLabel>
        {pinned.map(areaRow)}
        {pinned.length || folded ? null : (
          <p className="px-3 text-[13.5px] leading-normal text-muted">
            Star the areas you use in{" "}
            <Link to={`/b/${bid}/everything` as string} className="font-medium text-accent">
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
        <header className="glass sticky top-0 z-20 flex h-15 items-center gap-1 px-2 hairline-b lg:hidden">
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
          <main id="main" className="h-[calc(100dvh-60px-60px-env(safe-area-inset-bottom))] lg:h-dvh lg:py-3 lg:pe-3">
            <div className="h-full overflow-hidden lg:rounded-[22px] lg:ring-1 lg:ring-hairline">
              <Outlet />
            </div>
          </main>
        ) : (
          <main
            id="main"
            className="mx-auto w-full max-w-[1200px] animate-in px-4 pt-6 pb-28 sm:px-8 sm:pt-9 lg:pb-12"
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

      {/* A phone: the same four, under the thumb. */}
      <nav
        aria-label="Main, at the bottom"
        className="glass fixed inset-x-0 bottom-0 z-30 grid auto-cols-fr grid-flow-col pb-[env(safe-area-inset-bottom)] shadow-[inset_0_1px_0_var(--hairline)] lg:hidden"
      >
        <BarLink bid={bid} id="today" label="Home" icon={LayoutGrid} active={at("today")} />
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
