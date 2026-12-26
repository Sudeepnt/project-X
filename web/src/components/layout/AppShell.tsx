/**
 * The frame around every client page. The menu is deliberately short: the cockpit, what waits for a yes,
 * the ask box and "Everything", plus the few areas a person pinned. Every other area is one step away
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
  LogOut,
  type LucideIcon,
  Moon,
  Plus,
  Search,
  Settings,
  Shapes,
  Sparkles,
  Store,
  Sun,
  Wand2,
} from "lucide-react";
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { AskSheet } from "@/cockpit/AskBox";
import { target } from "@/cockpit/go";
import { NotYours } from "@/cockpit/Lost";
import { usePins } from "@/cockpit/pins";
import { matchScore, placesOf, visibleAreas } from "@/cockpit/places";
import { HiddenTabs } from "@/components/kit";
import { Badge, Kbd } from "@/components/ui";
import { AREAS, areaById, recordPath } from "@/hubs/registry";
import type { HubMeta } from "@/hubs/types";
import { api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { cn } from "@/lib/cn";
import { formatNumber, timeAgo } from "@/lib/format";
import { bpath, useAction, useApi, useMe } from "@/lib/queries";
import type { Notification } from "@/lib/types";

const countPath = (bid: string) => bpath(bid, "/decisions/count");

export function useTheme(): [string, (t: string) => void] {
  const [theme, setTheme] = useState(() => localStorage.getItem("px-theme") ?? "system");
  useEffect(() => {
    const apply = () => {
      const dark = theme === "dark" || (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
      document.documentElement.dataset.theme = dark ? "dark" : "light";
    };
    apply();
    localStorage.setItem("px-theme", theme);
    const mq = matchMedia("(prefers-color-scheme: dark)");
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, [theme]);
  return [theme, setTheme];
}

const menuItem =
  "flex cursor-default items-center gap-2 rounded-[8px] px-2.5 py-2 text-[14px] outline-none data-[highlighted]:bg-fill-2";
const menuPanel = "z-50 rounded-[12px] bg-elevated p-1.5 shadow-[var(--shadow-lg)] ring-1 ring-hairline animate-in";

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
  const current = data?.businesses.find((b) => b.id === bid);
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger
        aria-label={current ? `${current.name}: switch business` : "Switch business"}
        className={cn(
          "flex min-w-0 items-center gap-2.5 rounded-[10px] px-2 py-1.5 text-start hover:bg-fill-2",
          compact ? "max-w-full" : "w-full",
        )}
      >
        <span className="flex size-8 shrink-0 items-center justify-center rounded-[9px] bg-accent-fill text-[14px] font-semibold text-white">
          {current?.name.slice(0, 1) ?? "·"}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[14px] font-semibold">{current?.name ?? "Business"}</span>
          {compact ? null : (
            <span className="block truncate text-[12px] text-muted first-letter:uppercase">
              {current?.plan} plan{current?.practice_mode ? " · practice" : ""}
            </span>
          )}
        </span>
        <ChevronsUpDown className="size-4 shrink-0 text-faint" aria-hidden />
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={6}
          className={cn(menuPanel, "max-w-[calc(100vw-24px)] min-w-60")}
        >
          <DropdownMenu.Label className="px-2.5 pt-1.5 pb-1 text-[12px] text-muted">Your businesses</DropdownMenu.Label>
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
          <DropdownMenu.Item onSelect={() => navigate({ to: "/onboarding" })} className={cn(menuItem, "text-accent")}>
            <Plus className="size-4" /> New business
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

function Notifications({ bid }: { bid: string }) {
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
      <Popover.Trigger
        className="relative rounded-full p-2 text-text-2 hover:bg-fill-2"
        aria-label={data?.unread ? "Notifications, some unread" : "Notifications"}
      >
        <Bell className="size-[18px]" />
        {data?.unread ? (
          <span className="absolute top-1.5 end-1.5 size-2 rounded-full bg-critical ring-2 ring-[var(--bg)]" />
        ) : null}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          align="end"
          sideOffset={8}
          className="z-50 max-h-[70vh] w-[min(360px,calc(100vw-24px))] overflow-y-auto rounded-[16px] bg-elevated p-2 shadow-[var(--shadow-lg)] ring-1 ring-hairline animate-in"
        >
          <div className="px-2.5 pt-1.5 pb-2 text-[13px] font-semibold">Notifications</div>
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

const groupHeading = "text-[12px] text-faint [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5";
const commandItem =
  "flex cursor-default items-center gap-3 rounded-[10px] px-2.5 py-2 text-[14px] text-text data-[selected=true]:bg-fill-2";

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
  const asking = typed.trim();
  return (
    <Command.Dialog
      open={open}
      onOpenChange={setOpen}
      label="Search"
      filter={matchScore}
      overlayClassName="fixed inset-0 z-50 bg-black/25 animate-in"
      contentClassName="fixed top-[12vh] left-1/2 z-50 w-[min(640px,calc(100vw-24px))] -translate-x-1/2 overflow-hidden rounded-[16px] bg-elevated shadow-[var(--shadow-lg)] ring-1 ring-hairline"
    >
      <div className="flex items-center gap-2 px-4 hairline-b">
        <Search className="size-4 text-faint" aria-hidden />
        <Command.Input
          autoFocus
          value={typed}
          onValueChange={setTyped}
          placeholder="Find an area, a tab, or ask for anything"
          className="h-12 min-w-0 flex-1 bg-transparent text-[16px] placeholder:text-faint focus-visible:outline-none!"
        />
        <Kbd>esc</Kbd>
      </div>
      <Command.List className="max-h-[56vh] overflow-y-auto p-2">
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

function PersonMenu({ bid, side, compact }: { bid: string; side: "top" | "bottom"; compact?: boolean }) {
  const { data: me } = useMe();
  const navigate = useNavigate();
  const [theme, setTheme] = useTheme();
  const logout = async () => {
    await api.post("/api/v1/auth/logout");
    window.location.href = "/login";
  };
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger
        aria-label="Your account"
        className={cn(
          "flex items-center gap-2.5 text-start hover:bg-fill-2",
          compact ? "rounded-full p-1" : "w-full rounded-[10px] px-3 py-2",
        )}
      >
        <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-fill text-[12px] font-semibold">
          {me?.user?.name.slice(0, 1)}
        </span>
        {compact ? null : <span className="min-w-0 flex-1 truncate text-[13px]">{me?.user?.name}</span>}
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          side={side}
          align={compact ? "end" : "start"}
          sideOffset={6}
          className={cn(menuPanel, "min-w-56")}
        >
          <div className="px-2.5 py-2 text-[12px] text-muted">{me?.user?.email}</div>
          {(
            [
              ["light", "Light"],
              ["dark", "Dark"],
              ["system", "Same as this device"],
            ] as const
          ).map(([t, label]) => (
            <DropdownMenu.CheckboxItem
              key={t}
              checked={theme === t}
              onCheckedChange={() => setTheme(t)}
              className={menuItem}
            >
              {t === "dark" ? <Moon className="size-4" /> : <Sun className="size-4" />}
              <span className="flex-1">{label}</span>
              <DropdownMenu.ItemIndicator>
                <CheckCircle2 className="size-4 text-accent" aria-hidden />
              </DropdownMenu.ItemIndicator>
            </DropdownMenu.CheckboxItem>
          ))}
          <DropdownMenu.Separator className="my-1 h-px bg-hairline" />
          {me?.businesses.find((b) => b.id === bid)?.areas?.length ? null : (
            <DropdownMenu.Item onSelect={() => navigate({ to: `/b/${bid}/settings` as string })} className={menuItem}>
              <Settings className="size-4" /> Settings
            </DropdownMenu.Item>
          )}
          {me?.user?.desk ? (
            <DropdownMenu.Item onSelect={() => navigate({ to: "/desk" as string })} className={menuItem}>
              <Store className="size-4" /> {BRAND.desk}
            </DropdownMenu.Item>
          ) : null}
          <DropdownMenu.Item onSelect={logout} className={cn(menuItem, "text-critical")}>
            <LogOut className="size-4" /> Sign out
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

const sideLink = (active: boolean) =>
  cn(
    "flex w-full items-center gap-3 rounded-[10px] px-3 py-[7px] text-start text-[14px] font-medium transition-colors",
    active ? "bg-accent-soft text-accent" : "text-text-2 hover:bg-fill-2 hover:text-text",
  );

function SideLink({
  bid,
  item,
  active,
}: {
  bid: string;
  item: { id: string; label: string; icon: LucideIcon; count?: string | null };
  active: boolean;
}): ReactNode {
  const Icon = item.icon;
  return (
    <Link to={`/b/${bid}/${item.id}` as string} aria-current={active ? "page" : undefined} className={sideLink(active)}>
      <Icon className="size-[18px] shrink-0" aria-hidden />
      <span className="min-w-0 flex-1 truncate">{item.label}</span>
      {item.count ? <Badge tone={active ? "accent" : "warning"}>{item.count}</Badge> : null}
    </Link>
  );
}

const barItem = (active: boolean) =>
  cn(
    "relative flex h-[60px] flex-col items-center justify-center gap-1 text-[12px] font-medium",
    active ? "text-accent" : "text-text-2",
  );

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
      <span className="relative">
        <Icon className="size-[22px]" aria-hidden />
        {count ? (
          <span className="absolute -top-1.5 start-3.5 min-w-[18px] rounded-full bg-critical px-1 text-center text-[12px] leading-[18px] font-semibold text-white tabular">
            {count > 99 ? "99+" : count}
            <span className="sr-only"> waiting</span>
          </span>
        ) : null}
      </span>
      {label}
    </Link>
  );
}

export function AppShell() {
  const { bid } = useParams({ strict: false }) as { bid: string };
  const { data: me } = useMe();
  const { data: pending } = useApi<{ pending: number }>(countPath(bid), { refetchInterval: 30_000 });
  const path = useRouterState({ select: (s) => s.location.pathname });
  const navigate = useNavigate();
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
  const openAsk = (text?: string) =>
    setAsk({ open: true, draft: text ? { text, n: Date.now(), send: true } : undefined });

  const sidebar = (
    <nav className="flex h-full flex-col gap-1 overflow-y-auto px-3 py-3" aria-label="Main">
      <BusinessSwitcher bid={bid} waiting={waiting} />
      <button
        type="button"
        onClick={() => setCommandOpen(true)}
        className="mx-0.5 mt-2 mb-2 flex items-center gap-2 rounded-[10px] bg-fill-2 px-3 py-2 text-[13px] text-muted hover:text-text"
      >
        <Search className="size-4" aria-hidden /> Search
        <span className="ms-auto">
          <Kbd>⌘K</Kbd>
        </span>
      </button>
      <SideLink bid={bid} item={{ id: "today", label: "Home", icon: LayoutGrid }} active={at("today")} />
      <SideLink
        bid={bid}
        item={{ id: "decisions", label: "Waiting for you", icon: CheckCircle2, count: waitingText }}
        active={at("decisions")}
      />
      {whole ? (
        <button type="button" onClick={() => openAsk()} className={sideLink(false)}>
          <Sparkles className="size-[18px]" aria-hidden />
          <span className="flex-1">Ask</span>
        </button>
      ) : null}
      <SideLink bid={bid} item={{ id: "everything", label: "Everything", icon: Shapes }} active={at("everything")} />
      <div className="mt-1">
        <div className="px-3 pt-3 pb-1 text-[12px] font-semibold text-faint">Pinned</div>
        {pinned.length ? (
          pinned.map((a) => (
            <SideLink key={a.id} bid={bid} item={{ id: a.id, label: a.title, icon: a.icon }} active={at(a.id)} />
          ))
        ) : (
          <p className="px-3 py-1 text-[13px] leading-snug text-muted">
            Star the areas you use in{" "}
            <Link to={`/b/${bid}/everything` as string} className="font-medium text-accent">
              Everything
            </Link>{" "}
            and they stay here.
          </p>
        )}
      </div>
      <div className="mt-auto space-y-1 pt-4">
        {whole ? (
          <Link to={`/b/${bid}/settings` as string} className={sideLink(at("settings"))}>
            <Settings className="size-[18px]" aria-hidden /> Settings
          </Link>
        ) : null}
        <PersonMenu bid={bid} side="top" />
      </div>
    </nav>
  );

  return (
    <div className="min-h-dvh">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:start-2 focus:z-50 focus:rounded-[10px] focus:bg-elevated focus:px-3 focus:py-2 focus:text-[14px] focus:shadow-[var(--shadow-lg)]"
      >
        Skip to the page
      </a>
      <aside className="glass fixed inset-y-0 start-0 z-30 hidden w-[248px] shadow-[inset_-1px_0_0_var(--hairline)] lg:block">
        {sidebar}
      </aside>
      <div className="lg:ps-[248px]">
        <header className="glass sticky top-0 z-20 flex h-14 items-center gap-2 px-2 hairline-b sm:px-6 lg:px-8">
          <div className="min-w-0 shrink lg:hidden">
            <BusinessSwitcher bid={bid} waiting={waiting} compact />
          </div>
          {business?.practice_mode ? (
            <>
              <Badge tone="accent" className="hidden sm:inline-flex">
                Practice mode
              </Badge>
              <Badge tone="accent" className="sm:hidden">
                Practice
              </Badge>
            </>
          ) : null}
          <div className="ms-auto flex shrink-0 items-center gap-1">
            <button
              type="button"
              onClick={() => navigate({ to: `/b/${bid}/decisions` as string })}
              className="hidden rounded-full px-3 py-1.5 text-[13px] font-medium text-text-2 hover:bg-fill-2 lg:block"
            >
              {waitingText
                ? `${waitingText} waiting${business?.role === "viewer" ? "" : " for you"}`
                : "Nothing waiting"}
            </button>
            <button
              type="button"
              onClick={() => setCommandOpen(true)}
              aria-label="Search"
              className="rounded-full p-2 text-text-2 hover:bg-fill-2 lg:hidden"
            >
              <Search className="size-[18px]" />
            </button>
            <Notifications bid={bid} />
            <div className="lg:hidden">
              <PersonMenu bid={bid} side="bottom" compact />
            </div>
          </div>
        </header>
        {at("village") && !closed ? (
          // The village fills the window: a map in a box is no place to walk around in.
          <main id="main" className="h-[calc(100dvh-56px-60px-env(safe-area-inset-bottom))] lg:h-[calc(100dvh-56px)]">
            <Outlet />
          </main>
        ) : (
          <main
            id="main"
            className="mx-auto w-full max-w-[1200px] px-4 pt-6 pb-28 sm:px-8 sm:pt-8 lg:pb-8 animate-in"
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
            <Sparkles className="size-[22px]" aria-hidden />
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
