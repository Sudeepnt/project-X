/** The plan in seven steps, each passed only when the records prove it, and the two facts a person has to give. */
import { Check, Circle } from "lucide-react";
import { useDeferredValue, useEffect, useState } from "react";
import { Facts, FormSheet, Loaded, Section, useParam } from "@/components/kit";
import { Badge, Button, Card, Field, Input, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDay, formatNumber, sentence } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import type { Checks, Gate, PassMark, Stages } from "./types";
import { CLIENTS, checkWord, countryName, factWord, STAGES, stepWord } from "./words";

export function StagesTab() {
  const query = useApi<Stages>(STAGES);
  return <Loaded query={query}>{(s) => <Plan s={s} />}</Loaded>;
}

function CheckList({ checks }: { checks: Checks }) {
  return (
    <ul className="space-y-1.5 text-sm">
      {Object.entries(checks).map(([key, ok]) => (
        <li key={key} className="flex items-start gap-2.5">
          {ok ? (
            <Check className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
          ) : (
            <Circle className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
          )}
          <span className={ok ? undefined : "text-foreground/80"}>
            {checkWord(key)}
            <span className="sr-only">{ok ? " (done)" : " (not yet)"}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** What the server read, one line each. Shapes it doesn't know are left out, never shown raw. */
function evidence(g: Gate): [string, string][] {
  const out: [string, string][] = [];
  for (const [key, value] of Object.entries(g.evidence)) {
    if (typeof value === "number") out.push([factWord(key), formatNumber(value)]);
    else if (Array.isArray(value) && value.length) {
      const words = value.map((v) =>
        key.startsWith("countr") ? countryName(String(v)) : sentence(String(v).split(".").pop() ?? ""),
      );
      out.push([factWord(key), words.join(", ")]);
    } else if (key === "professionals" && value && typeof value === "object") {
      const kinds = Object.entries(value as Record<string, number>).map(([k, n]) => `${sentence(k)}: ${n}`);
      if (kinds.length) out.push([factWord(key), kinds.join(", ")]);
    }
  }
  return out;
}

function Step({ g, now }: { g: Gate; now: boolean }) {
  const [open, setOpen] = useState(now);
  const all = { ...g.deliverables, ...g.proof };
  const done = Object.values(all).filter(Boolean).length;
  const total = Object.keys(all).length;
  const seen = evidence(g);
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold">
            {g.stage + 1}. {stepWord(g.title)}
          </h3>
          <p className="text-[13px] text-muted-foreground">
            {done} of {total} done
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={g.passed ? "good" : now ? "accent" : "neutral"}>
            {g.passed ? "Passed" : now ? "We are here" : "Not yet"}
          </Badge>
          <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Hide" : "What it takes"}
          </Button>
        </div>
      </div>
      {open ? (
        <div className="mt-3 grid gap-5 sm:grid-cols-2">
          <div>
            <h4 className="mb-2 text-[13px] font-semibold text-foreground/80">Built</h4>
            <CheckList checks={g.deliverables} />
          </div>
          <div>
            <h4 className="mb-2 text-[13px] font-semibold text-foreground/80">Proven by the records</h4>
            <CheckList checks={g.proof} />
          </div>
          {seen.length ? (
            <div className="sm:col-span-2">
              <Facts rows={seen} />
            </div>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function Plan({ s }: { s: Stages }) {
  return (
    <div>
      <Section
        title="Seven steps"
        subtitle="The next step starts only when the one before it is proven, however long that takes. There are no dates."
        flush
      >
        <ol className="divide-y divide-border border-t border-border">
          {s.gates.map((g) => (
            <Step key={g.stage} g={g} now={g.stage === s.current_stage} />
          ))}
        </ol>
      </Section>
      <Known s={s} />
      {s.company_zero.pass_mark ? <Ours m={s.company_zero.pass_mark} /> : null}
    </div>
  );
}

function Ours({ m }: { m: PassMark }) {
  return (
    <Section
      title="Is our own business a success yet?"
      subtitle="We run it on our own product before we ask others to."
      action={<Badge tone={m.passed ? "good" : "neutral"}>{m.passed ? "Yes" : "Not yet"}</Badge>}
    >
      <CheckList checks={m.checks} />
      <div className="mt-3">
        <Facts
          rows={[
            ...m.months.map(
              (x) =>
                [
                  formatDay(`${x.month}-01`, { day: undefined, month: "long", year: "numeric" }),
                  x.net_minor > 0 ? "Made a profit" : x.net_minor < 0 ? "Made a loss" : "Neither profit nor loss",
                ] as [string, string],
            ),
            ["A person's time a day", `${formatNumber(m.founder_minutes_per_day)} min`],
            ["Not running by itself yet", m.loops_not_closed.map(sentence).join(", ")],
            [
              "Times somebody stepped in, 90 days",
              formatNumber(Object.values(m.rescues_90d).reduce((n, x) => n + x, 0)),
            ],
          ]}
        />
      </div>
    </Section>
  );
}

/* ------------------------------------------------------------------ the two facts only a person can know */

function Known({ s }: { s: Stages }) {
  const [form, setForm] = useParam("tell");
  const zero = s.facts.company_zero ?? null;
  const audit = s.facts.security_audit ?? null;
  const ours = useApi<{ name: string }>(zero ? `${CLIENTS}/${encodeURIComponent(zero)}` : null);
  const row = (title: string, value: string | null, none: string, key: string, first: boolean) => (
    <div className={cn("flex flex-wrap items-center justify-between gap-3 py-3", !first && "border-t border-border")}>
      <div className="min-w-0">
        <p className="text-sm font-medium">{title}</p>
        <p className={cn("text-[13px] break-words", value ? "text-foreground/80" : "text-muted-foreground")}>
          {value ?? none}
        </p>
      </div>
      <Button size="sm" onClick={() => setForm(key)}>
        {value ? "Change" : "Write it down"}
      </Button>
    </div>
  );
  return (
    <Card className="mb-5 px-5 py-4">
      <h2 className="text-[17px] font-semibold tracking-[-0.02em]">What only a person can know</h2>
      {row(
        "Which business is our own",
        zero ? (ours.data?.name ?? "A business that is no longer here") : null,
        "Not chosen yet. The first step can't be passed without it.",
        "own",
        true,
      )}
      {row(
        "Outside security check",
        audit,
        "Not done yet. It has to happen before the first customers.",
        "security",
        false,
      )}
      <OwnBusiness open={form === "own"} now={zero} onClose={() => setForm(null)} />
      <Security open={form === "security"} now={audit} onClose={() => setForm(null)} />
    </Card>
  );
}

function OwnBusiness({ open, now, onClose }: { open: boolean; now: string | null; onClose: () => void }) {
  const [find, setFind] = useState("");
  const [pick, setPick] = useState("");
  const search = useDeferredValue(find.trim());
  const list = useApi<{
    items: { business_id: string; name: string; practice: boolean }[];
    next_cursor: string | null;
  }>(`${CLIENTS}?limit=100${search ? `&search=${encodeURIComponent(search)}` : ""}`, { enabled: open });
  useEffect(() => {
    if (open) {
      setPick(now ?? "");
      setFind("");
    }
  }, [open, now]);
  const save = useAction(() => api.put("/api/v1/platform/facts/company_zero", { value: pick }), {
    invalidate: [STAGES],
    success: "Saved. The steps are read again from this business's records.",
    onSuccess: onClose,
  });
  const items = list.data?.items ?? [];
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Which business is our own"
      subtitle="The one we run ourselves on our own product. The first three steps are read from its records."
      submit="Save"
      pending={save.isPending}
      disabled={!pick || pick === now}
      onSubmit={() => save.mutate()}
    >
      <Field label="Find by name" hint={list.data?.next_cursor ? "There are more than fit in the list." : undefined}>
        {(id) => <Input id={id} value={find} onChange={(e) => setFind(e.target.value)} />}
      </Field>
      <Field label="Our own business">
        {(id) => (
          <Select
            id={id}
            value={items.some((b) => b.business_id === pick) ? pick : ""}
            onChange={(e) => setPick(e.target.value)}
          >
            <option value="">Choose a business</option>
            {items.map((b) => (
              <option key={b.business_id} value={b.business_id}>
                {b.practice ? `${b.name} (practice)` : b.name}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </FormSheet>
  );
}

function Security({ open, now, onClose }: { open: boolean; now: string | null; onClose: () => void }) {
  const [text, setText] = useState("");
  useEffect(() => {
    if (open) setText(now ?? "");
  }, [open, now]);
  const save = useAction(() => api.put("/api/v1/platform/facts/security_audit", { value: text.trim() }), {
    invalidate: [STAGES],
    success: "Saved",
    onSuccess: onClose,
  });
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Outside security check"
      subtitle="Only once it has really been done: it counts as proof, and it stays on record that you said so."
      submit="Save"
      pending={save.isPending}
      disabled={!text.trim() || text.trim() === now}
      onSubmit={() => save.mutate()}
    >
      <Field label="Who did it, when, and where the report is">
        {(id) => <Input id={id} required maxLength={300} value={text} onChange={(e) => setText(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}
