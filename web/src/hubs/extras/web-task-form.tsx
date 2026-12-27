/** Writing a job for a website, step by step, in words a person would use to explain it to someone. */
import { ArrowDown, ArrowUp, Plus, X } from "lucide-react";
import { useState } from "react";
import { FormSheet } from "@/components/kit";
import { Button, Field, Input, Select, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction } from "@/lib/queries";
import { extrasPaths, Notice } from "./parts";
import { blankStep, DOES, type DraftStep, draftOf, hostOf, SPOTS, type Spot, stepProblem, toStep } from "./steps";
import type { Job } from "./types";
import { JobReach, StepList } from "./web-tasks";

const firstSteps = (): DraftStep[] => [
  blankStep({ do: "goto" }),
  blankStep({ do: "read", spot: "next" }),
  blankStep({ do: "screenshot", as: "The page" }),
];

export function JobForm({
  bid,
  from,
  onClose,
  onMade,
}: {
  bid: string;
  from?: Job;
  onClose: () => void;
  onMade: (id: string) => void;
}) {
  const [name, setName] = useState(from?.name ?? "");
  const [why, setWhy] = useState(from?.description ?? "");
  const [steps, setSteps] = useState<DraftStep[]>(() => from?.steps.map(draftOf) ?? firstSteps());
  const [changes, setChanges] = useState(from ? !from.read_only : false);
  const [login, setLogin] = useState(from?.uses_secret ?? false);
  const [user, setUser] = useState("");
  const [pass, setPass] = useState("");
  const [more, setMore] = useState(() => {
    const own = new Set((from?.steps ?? []).filter((s) => s.do === "goto").map((s) => hostOf(s.url ?? "")));
    return (from?.allowed_hosts ?? []).filter((h) => !own.has(h.replace(/^www\./, ""))).join(", ");
  });
  const [tried, setTried] = useState(false);

  const set = (key: number, patch: Partial<DraftStep>) =>
    setSteps((all) => all.map((s) => (s.key === key ? { ...s, ...patch } : s)));
  const move = (i: number, by: number) =>
    setSteps((all) => {
      const next = [...all];
      const [s] = next.splice(i, 1);
      if (s) next.splice(i + by, 0, s);
      return next;
    });
  const typed = more
    .split(/[\s,;]+/)
    .map(hostOf)
    .filter(Boolean);
  const hosts = [...new Set([...steps.filter((s) => s.do === "goto").map((s) => hostOf(s.value)), ...typed])].filter(
    Boolean,
  );
  const needsLogin = steps.some((s) => s.secret);
  const loginMissing =
    login &&
    (steps.some((s) => s.secret === "username" && !user) || steps.some((s) => s.secret === "password" && !pass));
  const problem =
    name.trim().length < 2
      ? "Give the job a name."
      : steps[0]?.do !== "goto"
        ? "The first step has to open a page."
        : steps.some(stepProblem)
          ? "One of the steps isn't finished."
          : needsLogin && !login
            ? "A step uses stored sign-in details. Turn them on and fill them in."
            : loginMissing
              ? "Fill in the sign-in details the steps use."
              : null;

  const save = useAction(
    async () => {
      const made = await api.post<Job>(bpath(bid, "/browser/scripts"), {
        name: name.trim(),
        description: why.trim(),
        allowed_hosts: hosts,
        steps: steps.map(toStep),
        read_only: !changes,
        login: login
          ? Object.fromEntries(Object.entries({ username: user, password: pass }).filter(([, v]) => v))
          : null,
      });
      // There is no changing of a job that ran: the new one takes the old one's place.
      if (from) await api.delete(bpath(bid, `/browser/scripts/${from.id}`));
      return made;
    },
    {
      invalidate: extrasPaths(bid, "/browser"),
      success: from ? "Saved" : "Added. Start it when you are ready.",
      onSuccess: (j) => {
        onClose();
        onMade(j.id);
      },
    },
  );
  const toggleLogin = (on: boolean) => {
    setLogin(on);
    if (on && !needsLogin)
      setSteps((all) => {
        const at = all.findIndex((s) => s.do === "goto") + 1;
        return [
          ...all.slice(0, at),
          blankStep({ do: "fill", spot: "named", words: "Email", secret: "username" }),
          blankStep({ do: "fill", spot: "password", secret: "password" }),
          blankStep({ do: "click", spot: "says", words: "Sign in" }),
          ...all.slice(at),
        ];
      });
    if (!on) setSteps((all) => all.filter((s) => !s.secret));
  };

  return (
    <FormSheet
      open
      onClose={onClose}
      title={from ? `Change “${from.name}”` : "A new job on a website"}
      subtitle="Do it once yourself in another window and write down what you press and fill in."
      submit={from ? "Save" : "Add this job"}
      pending={save.isPending}
      onSubmit={() => {
        setTried(true);
        if (!problem) save.mutate();
      }}
    >
      <Field label="Name of the job">
        {(id) => (
          <Input
            id={id}
            maxLength={200}
            placeholder="Read the power bill"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        )}
      </Field>
      <Field label="What is it for?" hint="You can leave this empty.">
        {(id) => <Textarea id={id} rows={2} maxLength={2000} value={why} onChange={(e) => setWhy(e.target.value)} />}
      </Field>

      <div>
        <h3 className="mb-2 text-sm font-semibold">The steps</h3>
        <ol className="space-y-3">
          {steps.map((s, i) => (
            <StepFields
              key={s.key}
              s={s}
              n={i + 1}
              login={login}
              problem={tried ? stepProblem(s) : null}
              set={(patch) => set(s.key, patch)}
              onUp={i > 0 ? () => move(i, -1) : undefined}
              onDown={i < steps.length - 1 ? () => move(i, 1) : undefined}
              onRemove={steps.length > 1 ? () => setSteps(steps.filter((x) => x.key !== s.key)) : undefined}
            />
          ))}
        </ol>
        {steps.length < 60 ? (
          <Button
            className="mt-3"
            icon={<Plus className="size-4" aria-hidden />}
            onClick={() => setSteps([...steps, blankStep()])}
          >
            Add a step
          </Button>
        ) : null}
      </div>

      <div className="flex items-start justify-between gap-4">
        <span className="text-sm">
          It has to sign in there
          <span className="block text-[13px] text-muted-foreground">
            The details are locked away, and used only while the job runs. The AI never sees them.
          </span>
        </span>
        <Switch label="It has to sign in there" checked={login} onCheckedChange={toggleLogin} />
      </div>
      {login ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="User name or email there"
            hint={from?.uses_secret ? "Enter it again: stored details are never shown." : undefined}
          >
            {(id) => <Input id={id} autoComplete="off" value={user} onChange={(e) => setUser(e.target.value)} />}
          </Field>
          <Field label="Password there">
            {(id) => (
              <Input
                id={id}
                type="password"
                autoComplete="new-password"
                value={pass}
                onChange={(e) => setPass(e.target.value)}
              />
            )}
          </Field>
        </div>
      ) : null}

      <div className="flex items-start justify-between gap-4">
        <span className="text-sm">
          It changes something there
          <span className="block text-[13px] text-muted-foreground">
            Sending a form, ordering, booking, paying. Then it asks you every time. Turn this off only if it just reads.
          </span>
        </span>
        <Switch label="It changes something there" checked={changes} onCheckedChange={setChanges} />
      </div>

      <Field
        label="Other sites it may land on"
        hint="Only if signing in goes through another address. The sites in your steps are already allowed."
      >
        {(id) => (
          <Input id={id} placeholder="login.example.com" value={more} onChange={(e) => setMore(e.target.value)} />
        )}
      </Field>

      {hosts.length && !steps.some(stepProblem) ? (
        <div className="space-y-3">
          <h3 className="text-sm font-semibold">What you are saying yes to</h3>
          <JobReach
            job={{ allowed_hosts: hosts, steps: steps.map(toStep), read_only: !changes, uses_secret: needsLogin }}
          />
          <StepList steps={steps.map(toStep)} />
        </div>
      ) : null}
      {tried && problem ? <Notice tone="critical">{problem}</Notice> : null}
    </FormSheet>
  );
}

const VALUE: Record<string, string> = {
  goto: "Address of the page",
  fill: "What to type",
  select: "What to choose",
  expect: "Words the page must show",
};

function StepFields({
  s,
  n,
  login,
  problem,
  set,
  onUp,
  onDown,
  onRemove,
}: {
  s: DraftStep;
  n: number;
  login: boolean;
  problem: string | null;
  set: (patch: Partial<DraftStep>) => void;
  onUp?: () => void;
  onDown?: () => void;
  onRemove?: () => void;
}) {
  const spots = SPOTS[s.do];
  const icon = (label: string, act: (() => void) | undefined, child: React.ReactNode) => (
    <Button variant="ghost" size="sm" aria-label={`${label} step ${n}`} disabled={!act} onClick={act}>
      {child}
    </Button>
  );
  return (
    <li className="rounded-xl bg-muted p-3">
      <div className="mb-2 flex items-center gap-2">
        <span className="text-[13px] font-medium">Step {n}</span>
        <span className="ms-auto flex">
          {icon("Move up", onUp, <ArrowUp className="size-4" aria-hidden />)}
          {icon("Move down", onDown, <ArrowDown className="size-4" aria-hidden />)}
          {icon("Remove", onRemove, <X className="size-4" aria-hidden />)}
        </span>
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        <Select
          aria-label={`Step ${n}: what to do`}
          value={s.do}
          onChange={(e) =>
            set({ do: e.target.value, spot: (SPOTS[e.target.value]?.[0]?.[0] ?? "says") as Spot, secret: "" })
          }
        >
          {DOES.map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </Select>
        {spots ? (
          <Select
            aria-label={`Step ${n}: where`}
            value={s.spot}
            onChange={(e) => set({ spot: e.target.value as Spot })}
          >
            {spots.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </Select>
        ) : null}
        {spots && s.spot !== "password" ? (
          <Input
            aria-label={`Step ${n}: words on the page`}
            placeholder={s.spot === "exact" ? "For people who know web pages" : "The words you see there"}
            value={s.words}
            onChange={(e) => set({ words: e.target.value })}
          />
        ) : null}
        {s.do === "fill" && login ? (
          <Select
            aria-label={`Step ${n}: what goes in`}
            value={s.secret}
            onChange={(e) => set({ secret: e.target.value as DraftStep["secret"] })}
          >
            <option value="">These words</option>
            <option value="username">The stored user name</option>
            <option value="password">The stored password</option>
          </Select>
        ) : null}
        {VALUE[s.do] && !s.secret ? (
          <Input
            aria-label={`Step ${n}: ${VALUE[s.do]?.toLowerCase()}`}
            placeholder={s.do === "goto" ? "https://power.example.com/bills" : VALUE[s.do]}
            value={s.value}
            onChange={(e) => set({ value: e.target.value })}
          />
        ) : null}
        {s.do === "read" || s.do === "screenshot" ? (
          <Input
            aria-label={`Step ${n}: name for it`}
            placeholder={s.do === "read" ? "Call it, for example, Amount due" : "Call the picture"}
            maxLength={60}
            value={s.as}
            onChange={(e) => set({ as: e.target.value })}
          />
        ) : null}
      </div>
      {problem ? <p className="mt-2 text-[13px] text-destructive">{problem}</p> : null}
    </li>
  );
}
