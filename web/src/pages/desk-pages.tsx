/** The employee's side beyond the map: the frame around it, how each kind of work is done, and the team. */
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { Link, Outlet, useRouterState } from "@tanstack/react-router";
import { ChevronDown, LogOut, Moon, NotebookPen, Sun, Users } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { useTheme } from "@/components/layout/AppShell";
import { Badge, Button, Card, EmptyState, Field, Input, PageHeader, Select, Sheet, Textarea } from "@/components/ui";
import { DESK_PAGES } from "@/hubs/registry";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatPercent, timeAgo } from "@/lib/format";
import { useAction, useApi, useMe } from "@/lib/queries";
import { Line } from "@/village/panel";
import type { TeamRow } from "@/village/types";
import { waited } from "@/village/words";
import { LoadError, Loading } from "./system";

export function DeskShell() {
  const { data: me } = useMe();
  const [theme, setTheme] = useTheme();
  const path = useRouterState({ select: (s) => s.location.pathname });
  const dark = document.documentElement.dataset.theme === "dark";
  const ours = !!me?.user?.desk;
  const staff = !!me?.user?.is_staff;
  const link = (d: (typeof DESK_PAGES)[number]) => ({ to: `/desk/${d.id}`, label: d.title });
  const tabs = [
    ...(ours
      ? [
          { to: "/desk", label: "Round" },
          { to: "/desk/how", label: "How work is done" },
        ]
      : []),
    ...(staff ? [{ to: "/desk/team", label: "Team" }] : []),
    // An outside expert's cases are for the expert; our own people see them only when they are one too.
    ...DESK_PAGES.filter((d) => (d.outside ? !ours || me?.user?.professional : ours && !d.staffOnly)).map(link),
  ];
  const more = staff ? DESK_PAGES.filter((d) => d.staffOnly).map(link) : [];
  const moreOn = more.find((t) => path.startsWith(t.to));
  const map = path === "/desk" || path === "/desk/";
  return (
    <div className={cn("flex flex-col", map ? "h-dvh" : "min-h-dvh")}>
      <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-1 bg-surface px-4 hairline-b">
        <span className="mr-3 text-[15px] font-semibold tracking-[-0.02em]">
          Project X <span className="hidden sm:inline">desk</span>
        </span>
        <nav className="flex items-center gap-0.5 overflow-x-auto" aria-label="Desk">
          {tabs.map((t) => {
            const on = t.to === "/desk" ? map : path.startsWith(t.to);
            return (
              <Link
                key={t.to}
                to={t.to as string}
                aria-current={on ? "page" : undefined}
                className={cn(
                  "rounded-full px-3 py-1.5 text-[13.5px] font-medium whitespace-nowrap",
                  on ? "bg-accent-soft text-accent" : "text-text-2 hover:bg-fill-2",
                )}
              >
                {t.label}
              </Link>
            );
          })}
        </nav>
        {more.length ? (
          <DropdownMenu.Root>
            <DropdownMenu.Trigger
              className={cn(
                "flex items-center gap-1 rounded-full px-3 py-1.5 text-[13.5px] font-medium whitespace-nowrap",
                moreOn ? "bg-accent-soft text-accent" : "text-text-2 hover:bg-fill-2",
              )}
            >
              {moreOn?.label ?? "More"}
              <ChevronDown className="size-3.5" aria-hidden />
            </DropdownMenu.Trigger>
            <DropdownMenu.Portal>
              <DropdownMenu.Content
                align="start"
                sideOffset={6}
                className="z-50 min-w-52 rounded-[14px] bg-surface p-1.5 shadow-[var(--shadow-lg)] ring-1 ring-hairline"
              >
                {more.map((t) => (
                  <DropdownMenu.Item key={t.to} asChild>
                    <Link
                      to={t.to as string}
                      className="block rounded-[9px] px-3 py-2 text-[14px] outline-none data-[highlighted]:bg-fill"
                    >
                      {t.label}
                    </Link>
                  </DropdownMenu.Item>
                ))}
              </DropdownMenu.Content>
            </DropdownMenu.Portal>
          </DropdownMenu.Root>
        ) : null}
        <div className="ml-auto flex items-center gap-1">
          <span className="mr-1 hidden text-[13px] text-muted md:inline">{me?.user?.name}</span>
          {me?.businesses.length ? (
            <Link
              to="/"
              className="rounded-full px-3 py-1.5 text-[13px] font-medium whitespace-nowrap text-text-2 hover:bg-fill-2"
            >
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
      {map ? (
        <div className="min-h-0 flex-1">
          <Outlet />
        </div>
      ) : (
        <main className="mx-auto w-full max-w-[1000px] px-4 py-6 sm:px-8 sm:py-8">
          <Outlet />
        </main>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- how work is done */

interface Pack {
  pack: string;
  title: string;
  version: number;
  steps: string[];
  quality: { ran: number; changed: number; turned_down: number; undone: number };
  notes: { id: string; text: string; minutes: number; at: string }[];
}

function StepsEditor({ pack, onClose }: { pack: Pack | null; onClose: () => void }) {
  const [steps, setSteps] = useState("");
  const [change, setChange] = useState("");
  const [answers, setAnswers] = useState<string[]>([]);
  useEffect(() => {
    if (!pack) return;
    setSteps(pack.steps.join("\n"));
    setChange("");
    setAnswers(pack.notes.map((n) => n.id));
  }, [pack]);
  const save = useAction(
    () =>
      api.put(`/api/v1/bench/sops/${pack?.pack}`, {
        steps: steps
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
        change,
        notes: answers,
      }),
    {
      invalidate: ["/api/v1/bench/sops"],
      success: "Published. Agents and people follow it from now on.",
      onSuccess: onClose,
    },
  );
  return (
    <Sheet
      open={!!pack}
      onOpenChange={(o) => !o && onClose()}
      title={pack?.title ?? ""}
      subtitle="These steps go in front of every agent doing this work, for every business that hasn't written its own."
      footer={
        <Button
          variant="primary"
          loading={save.isPending}
          disabled={change.trim().length < 3 || !steps.trim()}
          onClick={() => save.mutate()}
        >
          Publish
        </Button>
      }
    >
      {pack ? (
        <form
          className="space-y-4"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <Field label="The steps" hint="One step on each line, in the order they're done.">
            {(id) => (
              <Textarea
                id={id}
                className="min-h-64 text-[14px]"
                value={steps}
                onChange={(e) => setSteps(e.target.value)}
              />
            )}
          </Field>
          <Field label="What you changed, and why">
            {(id) => (
              <Input id={id} required minLength={3} value={change} onChange={(e) => setChange(e.target.value)} />
            )}
          </Field>
          {pack.notes.length ? (
            <fieldset>
              <legend className="mb-1.5 text-[13px] font-medium text-text-2">Notes from hand work this answers</legend>
              {pack.notes.map((n) => (
                <label key={n.id} className="flex items-start gap-2 py-1 text-[14px]">
                  <input
                    type="checkbox"
                    className="mt-1"
                    checked={answers.includes(n.id)}
                    onChange={(e) =>
                      setAnswers(e.target.checked ? [...answers, n.id] : answers.filter((a) => a !== n.id))
                    }
                  />
                  {n.text}
                </label>
              ))}
            </fieldset>
          ) : null}
        </form>
      ) : null}
    </Sheet>
  );
}

export function HowWorkIsDone() {
  const { data, error, refetch } = useApi<{ departments: string[]; packs: Pack[] }>("/api/v1/bench/sops");
  const [editing, setEditing] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div>
      <PageHeader
        title="How work is done"
        subtitle="The steps for each kind of work you own. Every time someone has to do a thing by hand, it should end up written here."
      />
      {error ? (
        // Staff who don't take work themselves have no steps of their own.
        <Card>
          <EmptyState
            icon={<NotebookPen className="size-6" />}
            title="This is for people on the desk"
            body="Add yourself under Team, with the departments you own, and their steps show up here."
            action={<Button onClick={() => refetch()}>Look again</Button>}
          />
        </Card>
      ) : !data ? (
        <Loading />
      ) : !data.packs.length ? (
        <Card>
          <EmptyState
            icon={<NotebookPen className="size-6" />}
            title="You don't own a department yet"
            body="Staff choose, under Team, who writes the steps for each department."
          />
        </Card>
      ) : (
        <ul className="space-y-3">
          {data.packs.map((p) => {
            const trouble = p.quality.turned_down + p.quality.undone;
            const shown = open === p.pack;
            return (
              <li key={p.pack}>
                <Card className="p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h2 className="text-[16px] font-semibold tracking-[-0.01em]">{p.title}</h2>
                      <p className="mt-0.5 text-[13px] text-muted">
                        {p.version ? `Your version ${p.version}` : "The built-in steps"}
                        {p.quality.ran
                          ? `. Ran ${p.quality.ran} times: ${p.quality.changed} changed by a person, ${p.quality.turned_down} turned down, ${p.quality.undone} undone.`
                          : ". Hasn't run yet."}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {p.notes.length ? <Badge tone="warning">{p.notes.length} from hand work</Badge> : null}
                      {trouble ? <Badge tone="critical">{trouble} went wrong</Badge> : null}
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-expanded={shown}
                        onClick={() => setOpen(shown ? null : p.pack)}
                      >
                        {shown ? "Hide steps" : `${p.steps.length} steps`}
                      </Button>
                      <Button size="sm" onClick={() => setEditing(p.pack)}>
                        Edit
                      </Button>
                    </div>
                  </div>
                  {p.notes.length ? (
                    <ul className="mt-3 space-y-1.5 rounded-[12px] bg-[var(--warning-soft)] p-3.5 text-[14px]">
                      {p.notes.map((n) => (
                        <li key={n.id}>
                          {n.text} <span className="text-[12.5px] text-muted">({timeAgo(n.at)})</span>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  {shown ? (
                    <ol className="mt-3 list-decimal space-y-1 pl-5 text-[14px] text-text-2">
                      {p.steps.map((s) => (
                        <li key={s}>{s}</li>
                      ))}
                    </ol>
                  ) : null}
                </Card>
              </li>
            );
          })}
        </ul>
      )}
      <StepsEditor pack={data?.packs.find((p) => p.pack === editing) ?? null} onClose={() => setEditing(null)} />
    </div>
  );
}

/* ---------------------------------------------------------------- the team */

interface Person extends TeamRow {
  user_id: string | null;
  email: string | null;
  specialist_for: string[];
}
interface Department {
  key: string;
  title: string;
}
const OPS = "/api/v1/bench/operators";

function PersonSheet({
  person,
  adding,
  departments,
  onClose,
}: {
  person: Person | null;
  adding: boolean;
  departments: Department[];
  onClose: () => void;
}) {
  const [f, setF] = useState({ email: "", name: "", capacity: "10", status: "active", owns: [] as string[] });
  useEffect(() => {
    setF(
      person
        ? {
            email: person.email ?? "",
            name: person.display_name,
            capacity: String(person.capacity),
            status: person.status,
            owns: person.specialist_for,
          }
        : { email: "", name: "", capacity: "10", status: "active", owns: [] },
    );
  }, [person]);
  const save = useAction(
    () =>
      api.put(OPS, {
        ...(person?.user_id ? { user_id: person.user_id } : { email: f.email }),
        display_name: f.name,
        capacity: Number(f.capacity),
        status: f.status,
        modules: f.owns,
      }),
    {
      invalidate: [OPS, "/api/v1/village/desk"],
      success: person ? "Saved" : "They're on the desk",
      onSuccess: onClose,
    },
  );
  return (
    <Sheet
      open={adding || !!person}
      onOpenChange={(o) => !o && onClose()}
      title={person ? person.display_name : "Add someone to the desk"}
      subtitle={
        person
          ? (person.email ?? undefined)
          : "They need a Project X account first. Then they see the desk when they sign in."
      }
    >
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {person ? null : (
          <Field label="The email they sign in with">
            {(id) => (
              <Input
                id={id}
                type="email"
                required
                value={f.email}
                onChange={(e) => setF({ ...f, email: e.target.value })}
              />
            )}
          </Field>
        )}
        <Field label="Name businesses see" hint="A first name is enough.">
          {(id) => (
            <Input
              id={id}
              required
              maxLength={200}
              value={f.name}
              onChange={(e) => setF({ ...f, name: e.target.value })}
            />
          )}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Businesses they can look after">
            {(id) => (
              <Input
                id={id}
                type="number"
                min="1"
                max="100"
                required
                value={f.capacity}
                onChange={(e) => setF({ ...f, capacity: e.target.value })}
              />
            )}
          </Field>
          <Field label="Right now">
            {(id) => (
              <Select id={id} value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
                <option value="active">Working</option>
                <option value="paused">Away</option>
              </Select>
            )}
          </Field>
        </div>
        <fieldset>
          <legend className="text-[13px] font-medium text-text-2">Departments whose steps they write</legend>
          <div className="mt-1.5 grid grid-cols-2 gap-x-4">
            {departments.map((d) => (
              <label key={d.key} className="flex items-center gap-2 py-1 text-[14px]">
                <input
                  type="checkbox"
                  checked={f.owns.includes(d.key)}
                  onChange={(e) =>
                    setF({ ...f, owns: e.target.checked ? [...f.owns, d.key] : f.owns.filter((k) => k !== d.key) })
                  }
                />
                {d.title}
              </label>
            ))}
          </div>
        </fieldset>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {person ? "Save" : "Add to the desk"}
        </Button>
      </form>
    </Sheet>
  );
}

export function TeamPage() {
  const { data, error, refetch } = useApi<{ days: number; operators: Person[]; departments: Department[] }>(OPS);
  const [editing, setEditing] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const title = (key: string) => data?.departments.find((d) => d.key === key)?.title ?? key;
  return (
    <div>
      <PageHeader
        title="Team"
        subtitle={data ? `Who is on the desk, how full they are, and how the last ${data.days} days went.` : undefined}
        actions={
          <Button variant="primary" onClick={() => setAdding(true)}>
            Add someone
          </Button>
        }
      />
      {error ? (
        <LoadError error={error} retry={refetch} />
      ) : !data ? (
        <Loading />
      ) : !data.operators.length ? (
        <Card>
          <EmptyState
            icon={<Users className="size-6" />}
            title="Nobody is on the desk yet"
            body="Add the first person, then give them businesses to look after on the map."
          />
        </Card>
      ) : (
        <ul className="grid gap-4 md:grid-cols-2">
          {data.operators.map((r) => (
            <li key={r.operator_id}>
              <Card className="p-5">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="flex items-center gap-2 text-[16px] font-semibold">
                      {r.display_name}
                      {r.status === "active" ? null : <Badge>Away</Badge>}
                    </h2>
                    <p className="truncate text-[13px] text-muted">{r.email}</p>
                  </div>
                  <Button size="sm" onClick={() => setEditing(r.operator_id)}>
                    Edit
                  </Button>
                </div>
                <div className="mt-4 flex items-baseline justify-between text-[13px]">
                  <span className="text-text-2">Looks after</span>
                  <span className="tabular text-muted">
                    {r.businesses} of {r.capacity} businesses
                  </span>
                </div>
                <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-fill-2">
                  <div
                    className={cn(
                      "h-full rounded-full",
                      r.businesses >= r.capacity ? "bg-[#eb9a22]" : "bg-accent-fill",
                    )}
                    style={{ width: `${Math.min(100, (100 * r.businesses) / Math.max(1, r.capacity))}%` }}
                  />
                </div>
                <div className="mt-3">
                  <Line label="Finished">{r.done}</Line>
                  <Line label="In hand now">{r.in_hand}</Line>
                  <Line label="Handed back">{r.returned}</Line>
                  <Line label="Usual wait before starting">
                    {r.median_minutes_waiting == null ? "No work yet" : waited(Math.round(r.median_minutes_waiting))}
                  </Line>
                  <Line label="Right first time">
                    {r.accuracy == null ? "No work yet" : formatPercent(r.accuracy, 0)}
                  </Line>
                  <Line label="Writes the steps for">
                    {r.specialist_for.length ? r.specialist_for.map(title).join(", ") : "Nothing yet"}
                  </Line>
                </div>
              </Card>
            </li>
          ))}
        </ul>
      )}
      <PersonSheet
        person={data?.operators.find((o) => o.operator_id === editing) ?? null}
        adding={adding}
        departments={data?.departments ?? []}
        onClose={() => {
          setEditing(null);
          setAdding(false);
        }}
      />
    </div>
  );
}
