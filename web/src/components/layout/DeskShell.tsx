/**
 * The frame around our employees' side: the same panel clients have, with the round on top. "Take the next one" is the
 * main button because that is the job; what only staff may open sits under its own label.
 */
import { Outlet, useRouterState } from "@tanstack/react-router";
import { ArrowRight, Menu, NotebookPen, Route, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge } from "@/components/ui";
import { DESK_PAGES } from "@/hubs/registry";
import { api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { cn } from "@/lib/cn";
import { Link, useNavigate } from "@/lib/nav";
import { useAction, useApi, useMe } from "@/lib/queries";
import type { DeskView, QueueItem } from "@/village/types";
import { DESK } from "@/village/WorkPanel";
import { waited } from "@/village/words";
import { PersonMenu } from "./person";
import {
  besidePanel,
  IconButton,
  MainAction,
  Mark,
  PageSheet,
  SideCard,
  SideDrawer,
  SideLabel,
  SidePanel,
  SideRow,
  useFolded,
  useIsFolded,
  Wordmark,
} from "./side";

const link = (d: (typeof DESK_PAGES)[number]) => ({ to: `/desk/${d.id}`, label: d.title, icon: d.icon });

function Name() {
  const folded = useIsFolded();
  return (
    <Link to={"/desk" as string} aria-label={BRAND.desk} className="flex min-w-0 items-center gap-2.5 rounded-xl p-1">
      <Mark>{BRAND.name.slice(-1)}</Mark>
      {folded ? null : <Wordmark name={BRAND.name} note="Desk" />}
    </Link>
  );
}

export function DeskShell() {
  const { data: me } = useMe();
  const navigate = useNavigate();
  const path = useRouterState({ select: (s) => s.location.pathname });
  const map = path === "/desk" || path === "/desk/";
  // One client's boards need the room, as a map does.
  const board = useRouterState({ select: (s) => path === "/desk/floor" && "business" in s.location.search });
  const [folded, setFolded] = useFolded(map || board);
  const [menu, setMenu] = useState(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: going somewhere closes the menu
  useEffect(() => setMenu(false), [path]);
  const ours = !!me?.user?.desk;
  const staff = !!me?.user?.is_staff;
  const round = useApi<DeskView>(ours ? DESK : null, { refetchInterval: 30_000 });
  const waiting = (round.data?.houses ?? []).reduce((n, h) => n + h.waiting, 0);
  const longest = Math.max(0, ...(round.data?.houses ?? []).map((h) => (h.waiting ? h.oldest_minutes : 0)));
  const late = longest >= 120 || !!round.data?.houses.some((h) => h.urgent > 0);
  const free = (round.data?.queue ?? []).filter((q) => !q.mine);
  const take = useAction((q: QueueItem) => api.post(`/api/v1/bench/items/${q.business_id}/${q.item_id}/claim`), {
    invalidate: [DESK],
  });
  const next = async () => {
    const q = free[0];
    if (!q) return;
    await take.mutateAsync(q);
    setMenu(false);
    navigate({ to: "/desk" as string, search: { tab: "work", house: q.business_id, work: q.item_id } as never });
  };

  // An outside expert's cases are for the expert; our own people see them only when they are one too.
  const pages = DESK_PAGES.filter((d) => (d.outside ? !ours || me?.user?.professional : ours && !d.staffOnly)).map(
    link,
  );
  const behind = staff ? DESK_PAGES.filter((d) => d.staffOnly).map(link) : [];
  const row = (t: { to: string; label: string; icon: (typeof DESK_PAGES)[number]["icon"] }) => (
    <SideRow key={t.to} to={t.to} label={t.label} icon={t.icon} active={path.startsWith(t.to)} />
  );
  const rows = (
    <>
      {round.data?.me.operator && free.length ? (
        <MainAction
          icon={<ArrowRight className="size-4 shrink-0" aria-hidden />}
          label="Take the next one"
          count={String(free.length)}
          busy={take.isPending}
          onClick={next}
        />
      ) : null}
      {ours ? (
        <SideRow
          to="/desk"
          label="Round"
          icon={Route}
          active={map}
          count={waiting ? (waiting > 99 ? "99+" : String(waiting)) : null}
          strong
        />
      ) : null}
      {pages.map(row)}
      {ours ? row({ to: "/desk/how", label: "How work is done", icon: NotebookPen }) : null}
      {staff ? (
        <>
          <SideLabel>Only for staff</SideLabel>
          {row({ to: "/desk/team", label: "Team", icon: Users })}
          {behind.map(row)}
        </>
      ) : null}
    </>
  );
  const card =
    ours && waiting && !map ? (
      <SideCard long={staff} to="/desk" label={`${waiting} waiting for a person, the longest for ${waited(longest)}`}>
        <span className="flex items-center justify-between gap-2">
          <span className="eyebrow text-muted-foreground">Longest wait</span>
          <Badge tone={late ? "critical" : "good"}>{late ? "Late" : "On time"}</Badge>
        </span>
        <span className="mt-1.5 flex items-baseline gap-1.5">
          <span className="text-lg leading-none font-semibold tracking-[-0.02em] tabular">{waited(longest)}</span>
          <span className="text-[13px] text-muted-foreground">{waiting === 1 ? "1 waits" : `${waiting} wait`}</span>
        </span>
      </SideCard>
    ) : null;
  const foot = <PersonMenu note={staff ? "Staff" : ours ? "On the desk" : "Expert"} />;

  return (
    <div className="min-h-dvh bg-background">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:start-2 focus:z-50 focus:rounded-lg focus:bg-popover focus:px-3 focus:py-2 focus:text-sm focus:shadow-lg"
      >
        Skip to the page
      </a>
      <SidePanel label="Desk" folded={folded} onFold={setFolded} head={<Name />} card={card} foot={foot}>
        {rows}
      </SidePanel>
      <SideDrawer open={menu} onOpenChange={setMenu} label="Desk" head={<Name />} foot={foot}>
        {rows}
      </SideDrawer>
      <div className={cn("transition-[padding] duration-200", besidePanel(folded))}>
        <PageSheet folded={folded} />
        <header className="glass sticky top-0 z-30 flex h-14 items-center gap-1 px-2 hairline-b lg:hidden">
          <IconButton label="Menu" onClick={() => setMenu(true)} className="size-11">
            <Menu className="size-5" aria-hidden />
          </IconButton>
          <div className="min-w-0 flex-1">
            <Name />
          </div>
          <PersonMenu side="bottom" compact />
        </header>
        {map ? (
          // The round is a map: it gets the whole window beside the panel.
          <main id="main" className="h-[calc(100dvh-56px)] lg:h-dvh lg:py-2 lg:pe-2">
            <div className="h-full overflow-hidden lg:rounded-2xl">
              <Outlet />
            </div>
          </main>
        ) : (
          <main
            id="main"
            key={path}
            className={cn(
              "mx-auto w-full animate-in px-4 pt-5 pb-12 sm:px-7 lg:pt-9 lg:pb-14",
              board ? "max-w-[1560px]" : "max-w-[1240px]",
            )}
          >
            <Outlet />
          </main>
        )}
      </div>
    </div>
  );
}
