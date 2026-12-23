/**
 * The employee's side of the village. The same place clients trade in, seen as a round: every house is a business
 * we look after, and a lantern shows where someone is waiting for a person.
 */
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { LogOut, Moon, Sun } from "lucide-react";
import { useMemo, useState } from "react";
import { useTheme } from "@/components/layout/AppShell";
import { Badge, Button, Field, Segmented, Select, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { sentence } from "@/lib/format";
import { useAction, useApi, useMe } from "@/lib/queries";
import { KIND } from "@/village/kinds";
import { Heading, Line, Panel, useSmall } from "@/village/panel";
import { Checks, DisputePanel, Disputes, Team } from "@/village/StaffTabs";
import type { DeskHouse, DeskView, QueueItem, TeamRow } from "@/village/types";
import { type Mark, type Place, VillageView } from "@/village/VillageView";
import { DESK, WorkPanel } from "@/village/WorkPanel";
import { waited } from "@/village/words";
import { LoadError } from "./system";

type Tab = "work" | "join" | "disputes" | "team";
const MARKS: Mark[] = [{ id: "office", kind: "office", name: "Project X" }];

const late = (h: DeskHouse) => h.urgent > 0 || h.oldest_minutes >= 120;

function Queue({ items, onOpen }: { items: QueueItem[]; onOpen: (q: QueueItem) => void }) {
  return (
    <ul className="-mx-2">
      {items.map((q) => (
        <li key={q.item_id}>
          <button
            type="button"
            onClick={() => onOpen(q)}
            className="flex w-full items-center gap-3 rounded-[12px] px-2 py-2.5 text-left hover:bg-fill-2"
          >
            <span
              className={cn(
                "size-2.5 shrink-0 rounded-full",
                q.mine
                  ? "bg-accent-fill"
                  : q.priority <= 30 || q.waiting_minutes >= 120
                    ? "bg-critical"
                    : "bg-[#eb9a22]",
              )}
            />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[14px] font-medium">{q.business}</span>
              <span className="block truncate text-[12.5px] text-muted">
                {KIND[q.kind] ?? sentence(q.kind)}
                {q.role === "backup" ? ", as backup" : ""}
              </span>
            </span>
            <span className="tabular shrink-0 text-[12.5px] text-muted">{waited(q.waiting_minutes)}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function Assign({ house, team }: { house: DeskHouse; team: TeamRow[] }) {
  const save = useAction(
    (v: { operator_id: string; role: "primary" | "backup" }) =>
      api.put("/api/v1/bench/assignments", { business_id: house.business_id, ...v }),
    { invalidate: [DESK], success: "Saved" },
  );
  const pick = (role: "primary" | "backup", name: string | null, label: string) => (
    <Field label={label}>
      {(id) => (
        <Select
          id={id}
          value={team.find((t) => t.display_name === name)?.operator_id ?? ""}
          disabled={save.isPending}
          onChange={(e) => e.target.value && save.mutate({ operator_id: e.target.value, role })}
        >
          <option value="">Nobody yet</option>
          {team
            .filter((t) => t.status === "active")
            .map((t) => (
              <option key={t.operator_id} value={t.operator_id}>
                {t.display_name} ({t.businesses} of {t.capacity})
              </option>
            ))}
        </Select>
      )}
    </Field>
  );
  return (
    <div className="space-y-3">
      {pick("primary", house.operator, "Who looks after them")}
      {pick("backup", house.backup, "Who steps in")}
    </div>
  );
}

export function Desk() {
  const navigate = useNavigate();
  const small = useSmall();
  const [theme, setTheme] = useTheme();
  const { data: me } = useMe();
  const { data, error, refetch } = useApi<DeskView>(DESK, { refetchInterval: 15_000 });
  const {
    tab: asked,
    house,
    work,
    dispute,
  } = useSearch({ strict: false }) as {
    tab?: Tab;
    house?: string;
    work?: string;
    dispute?: string;
  };
  const go = (search: { tab?: Tab; house?: string; work?: string; dispute?: string }) =>
    navigate({ to: "/desk" as string, search: search as never });
  const tab: Tab = asked ?? "work";
  const [only, setOnly] = useState<"all" | "mine">("all");
  const claim = useAction((q: QueueItem) => api.post(`/api/v1/bench/items/${q.business_id}/${q.item_id}/claim`), {
    invalidate: [DESK],
  });
  const open = async (q: QueueItem) => {
    // Taking it is what opens it: until then nobody sees what the work is.
    if (!q.mine) await claim.mutateAsync(q);
    go({ tab: "work", house: q.business_id, work: q.item_id });
  };

  const houses = useMemo(
    () => (data?.houses ?? []).map((h, plot) => ({ ...h, plot })).filter((h) => only === "all" || h.role === "primary"),
    [data, only],
  );
  const places = useMemo<Place[]>(
    () =>
      houses.map((h) => ({
        id: h.business_id,
        plot: h.plot,
        name: h.name,
        trade: h.operator ?? "nobody", // one person's houses share a roof colour
        storeys: 1 + (h.waiting + h.in_hand > 0 ? 1 : 0) + (h.waiting + h.in_hand > 2 ? 1 : 0),
        lit: h.waiting + h.in_hand > 0,
        signal: h.waiting ? (late(h) ? "critical" : "warning") : h.in_hand ? "accent" : undefined,
        count: h.waiting || undefined,
        important: !h.operator,
        note: h.waiting
          ? `${h.waiting} waiting, the longest ${waited(h.oldest_minutes)}`
          : h.in_hand
            ? "someone is on it"
            : "all quiet",
      })),
    [houses],
  );
  const chosen = data?.houses.find((h) => h.business_id === house);
  const queue = data?.queue ?? [];
  const mine = queue.filter((q) => q.mine);
  const waiting = queue.filter((q) => !q.mine);
  const theirs = queue.filter((q) => q.business_id === house);
  const total = (data?.houses ?? []).reduce((n, h) => n + h.waiting, 0);
  const pick = (id: string | null) => go(id === "office" ? { tab: "work" } : { tab: asked, house: id ?? undefined });
  const close = () => go({ tab: asked });
  const side = !!(work || dispute || chosen);
  const inset = small
    ? { left: 0, right: 0, bottom: Math.round((window.innerHeight - 56) * 0.52) }
    : { left: 376, right: side ? 376 : 0, bottom: 0 };
  const dark = document.documentElement.dataset.theme === "dark";

  return (
    <div className="flex h-dvh flex-col">
      <header className="z-30 flex h-14 shrink-0 items-center gap-3 bg-surface px-4 hairline-b">
        <span className="text-[15px] font-semibold tracking-[-0.02em]">Project X desk</span>
        <span className="hidden text-[13px] text-muted sm:inline">{data?.me.name ?? me?.user?.name}</span>
        <div className="ml-auto flex items-center gap-1">
          {me?.businesses.length ? (
            <Link to="/" className="rounded-full px-3 py-1.5 text-[13px] font-medium text-text-2 hover:bg-fill-2">
              My business
            </Link>
          ) : null}
          <button
            type="button"
            aria-label={dark ? "Daytime" : "Night"}
            title={dark ? "Daytime" : "Night"}
            onClick={() => setTheme(theme === "dark" || dark ? "light" : "dark")}
            className="rounded-full p-2 text-text-2 hover:bg-fill-2"
          >
            {dark ? <Sun className="size-[18px]" /> : <Moon className="size-[18px]" />}
          </button>
          <button
            type="button"
            aria-label="Sign out"
            title="Sign out"
            onClick={async () => {
              await api.post("/api/v1/auth/logout");
              window.location.href = "/login";
            }}
            className="rounded-full p-2 text-text-2 hover:bg-fill-2"
          >
            <LogOut className="size-[18px]" />
          </button>
        </div>
      </header>
      <div className="min-h-0 flex-1">
        {error ? (
          <div className="p-6">
            <LoadError error={error} retry={refetch} />
          </div>
        ) : (
          <VillageView
            label="The businesses we look after"
            places={places}
            marks={MARKS}
            selected={house ?? null}
            onSelect={pick}
            inset={inset}
          >
            {small && side ? null : (
              <Panel
                side="left"
                title={
                  tab === "work" ? "Work" : tab === "join" ? "New businesses" : tab === "disputes" ? "Disputes" : "Team"
                }
                subtitle={
                  data
                    ? tab === "work"
                      ? total
                        ? `${total} waiting for a person`
                        : "Nobody is waiting"
                      : tab === "join"
                        ? "Check each one is really registered"
                        : tab === "disputes"
                          ? "Read both sides, then decide"
                          : "Who looks after whom, and how it's going"
                    : "Opening the desk"
                }
                header={
                  data?.me.staff ? (
                    <div className="px-5 pb-4">
                      <Segmented
                        value={tab}
                        onChange={(t) => go({ tab: t })}
                        size="sm"
                        className="w-full [&>button]:flex-1"
                        options={[
                          { value: "work", label: "Work" },
                          { value: "join", label: `Joining ${data.checks?.length || ""}` },
                          { value: "disputes", label: `Disputes ${data.disputes?.length || ""}` },
                          { value: "team", label: "Team" },
                        ]}
                      />
                    </div>
                  ) : null
                }
              >
                {!data ? (
                  <div className="space-y-3">
                    <Skeleton className="h-12" />
                    <Skeleton className="h-12" />
                    <Skeleton className="h-12" />
                  </div>
                ) : tab === "join" ? (
                  <Checks checks={data.checks ?? []} />
                ) : tab === "disputes" ? (
                  <Disputes rows={data.disputes ?? []} onOpen={(ref) => go({ tab, dispute: ref })} />
                ) : tab === "team" ? (
                  <Team rows={data.team ?? []} days={data.team_days ?? 30} />
                ) : (
                  <>
                    {mine.length ? (
                      <>
                        <h3 className="mb-1 text-[13px] font-semibold text-text-2">In your hands</h3>
                        <Queue items={mine} onOpen={open} />
                      </>
                    ) : null}
                    {waiting.length ? (
                      <>
                        <h3 className={cn("mb-1 text-[13px] font-semibold text-text-2", mine.length && "mt-4")}>
                          Next for you
                        </h3>
                        <Queue items={waiting} onOpen={open} />
                      </>
                    ) : null}
                    {!queue.length ? (
                      <p className="py-6 text-center text-[14px] text-muted">
                        {data.me.operator
                          ? "Nothing for you right now."
                          : "You see every house here. Work is taken by the people on the desk."}
                      </p>
                    ) : null}
                    {data.me.operator ? (
                      <div className="mt-4 flex items-center justify-between">
                        <span className="text-[13px] text-muted">Houses on the map</span>
                        <Segmented
                          size="sm"
                          value={only}
                          onChange={setOnly}
                          options={[
                            { value: "all", label: "All" },
                            { value: "mine", label: "Mine" },
                          ]}
                        />
                      </div>
                    ) : null}
                  </>
                )}
              </Panel>
            )}
            {work && house ? (
              <WorkPanel key={work} business={house} item={work} onClose={() => go({ tab: "work", house })} />
            ) : dispute ? (
              <DisputePanel key={dispute} id={dispute} onClose={close} />
            ) : chosen ? (
              <Panel
                side="right"
                title={chosen.name}
                subtitle={chosen.operator ? `${chosen.operator} looks after them` : "Nobody looks after them yet"}
                onClose={close}
              >
                <div className="flex flex-wrap gap-1.5">
                  {chosen.waiting ? (
                    <Badge tone={late(chosen) ? "critical" : "warning"}>{chosen.waiting} waiting</Badge>
                  ) : (
                    <Badge tone="good">All quiet</Badge>
                  )}
                  {chosen.in_hand ? <Badge tone="accent">{chosen.in_hand} in hand</Badge> : null}
                </div>
                <div className="mt-3">
                  {chosen.waiting ? <Line label="Longest wait">{waited(chosen.oldest_minutes)}</Line> : null}
                  <Line label="Steps in when they're away">{chosen.backup ?? "Nobody yet"}</Line>
                </div>
                {theirs.length ? (
                  <>
                    <Heading>Work you can take</Heading>
                    <ul className="space-y-2">
                      {theirs.map((q) => (
                        <li key={q.item_id} className="flex items-center justify-between gap-3">
                          <span className="min-w-0">
                            <span className="block text-[14px]">{KIND[q.kind] ?? sentence(q.kind)}</span>
                            <span className="block text-[12.5px] text-muted">Waiting {waited(q.waiting_minutes)}</span>
                          </span>
                          <Button
                            size="sm"
                            variant={q.mine ? "secondary" : "primary"}
                            loading={claim.isPending}
                            onClick={() => open(q)}
                          >
                            {q.mine ? "Open" : "Take it"}
                          </Button>
                        </li>
                      ))}
                    </ul>
                    <p className="mt-3 text-[12.5px] text-muted">You see what the work is once you take it.</p>
                  </>
                ) : null}
                {data?.me.staff ? (
                  <>
                    <Heading>People</Heading>
                    <Assign house={chosen} team={data.team ?? []} />
                  </>
                ) : null}
              </Panel>
            ) : null}
          </VillageView>
        )}
      </div>
    </div>
  );
}
