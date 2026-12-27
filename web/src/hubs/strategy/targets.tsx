/** What we aim for: a number the business already reports, where it should be, and by when. */
import { Plus, Target as TargetIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { FormSheet, Loaded, MoneyInput, Section, useParam } from "@/components/kit";
import { Button, EmptyState, Field, Input, Segmented, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDay } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Bar, Go, Pill, partPath, touched } from "./parts";
import type { Measure, Target, Targets } from "./types";
import { partName, shown, targetSentence, targetWord, today } from "./words";

type Direction = "up" | "down";

/** What a person types, in the number the server keeps: 25 (percent) is 0.25. */
const toServer = (text: string, unit: string | undefined): number | null => {
  const clean = text.replace(/[,\s%]/g, "");
  if (!/^\d*\.?\d+$|^\d+\.?$/.test(clean)) return null;
  const n = Number(clean);
  return unit === "share" ? Math.round(n * 100) / 10000 : n;
};
const fromServer = (n: number | undefined, unit: string | undefined): string =>
  n == null ? "" : unit === "share" ? String(Math.round(n * 10000) / 100) : String(n);

function TargetForm({ bid, target, onClose }: { bid: string; target?: Target; onClose: () => void }) {
  const measures = useApi<{ currency: string; items: Measure[] }>(bpath(bid, "/strategy/measures"));
  const [title, setTitle] = useState(target?.title ?? "");
  const [metric, setMetric] = useState(target?.metric ?? "");
  const [direction, setDirection] = useState<Direction>(target?.direction === "down" ? "down" : "up");
  const [text, setText] = useState(target?.unit === "money" ? "" : fromServer(target?.target, target?.unit));
  const [money, setMoney] = useState<number | null>(target?.unit === "money" ? target.target : null);
  const [due, setDue] = useState(target?.due_date ?? "");
  const all = measures.data?.items ?? [];
  const chosen = all.find((m) => m.metric === metric);
  const unit = chosen?.unit ?? target?.unit;
  const currency = measures.data?.currency ?? "USD";
  const value = unit === "money" ? money : toServer(text, unit);
  const wrong = unit !== "money" && text.trim() !== "" && value == null ? "Type a number." : null;
  const save = useAction(
    () => {
      const body = { title: title.trim(), target: value, direction, due_date: due };
      return target
        ? api.patch(bpath(bid, `/strategy/objectives/${target.id}`), body)
        : api.post(bpath(bid, "/strategy/objectives"), { ...body, metric });
    },
    {
      invalidate: touched(bid),
      success: target ? "Target changed" : "Target set. Progress counts from today's number.",
      onSuccess: onClose,
    },
  );
  const modules = [...new Set(all.map((m) => m.module))];
  return (
    <FormSheet
      open
      onClose={onClose}
      title={target ? "Change this target" : "Set a target"}
      subtitle={target ? undefined : "Pick a number the business already keeps, and say where it should be."}
      submit={target ? "Save changes" : "Set target"}
      pending={save.isPending}
      disabled={!title.trim() || !metric || value == null || !due}
      onSubmit={() => save.mutate()}
    >
      <Field
        label="Which number?"
        hint={target ? "The number itself can't be swapped. Set a new target for another one." : undefined}
      >
        {(id) => (
          <Select
            id={id}
            value={metric}
            disabled={!!target}
            onChange={(e) => {
              const m = all.find((x) => x.metric === e.target.value);
              setMetric(e.target.value);
              setText("");
              setMoney(null);
              if (m) setDirection(m.direction === "down" ? "down" : "up");
            }}
          >
            <option value="">{measures.data ? "Choose a number" : "Loading"}</option>
            {modules.map((mod) => (
              <optgroup key={mod} label={partName(mod)}>
                {all
                  .filter((m) => m.module === mod)
                  .map((m) => (
                    <option key={m.metric} value={m.metric}>
                      {m.label}
                    </option>
                  ))}
              </optgroup>
            ))}
          </Select>
        )}
      </Field>
      {chosen ? (
        <p className="rounded-xl bg-muted px-3.5 py-2.5 text-sm text-foreground/80">
          Where it stands now:{" "}
          <span className="font-medium text-foreground">{shown(chosen.value, chosen.unit, currency)}</span>
        </p>
      ) : null}
      <Field label="What do you want to reach?" hint="In your own words, so everyone knows what it is for.">
        {(id) => (
          <Input
            id={id}
            maxLength={200}
            placeholder="Win ten more regular customers"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        )}
      </Field>
      <div>
        <p className="mb-1.5 text-[13px] font-medium text-foreground/80">Which way is better?</p>
        <Segmented<Direction>
          value={direction}
          onChange={setDirection}
          options={[
            { value: "up", label: "Reach at least" },
            { value: "down", label: "Get down to" },
          ]}
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={unit === "share" ? "Target, in percent" : "Target"} error={wrong}>
          {(id) =>
            unit === "money" ? (
              <MoneyInput id={id} value={money} onChange={setMoney} currency={currency} />
            ) : (
              <Input
                id={id}
                inputMode="decimal"
                className="tabular"
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
            )
          }
        </Field>
        <Field label="By when">
          {(id) => <Input id={id} type="date" min={today()} value={due} onChange={(e) => setDue(e.target.value)} />}
        </Field>
      </div>
    </FormSheet>
  );
}

function Row({
  bid,
  t,
  currency,
  onChange,
  lit,
}: {
  bid: string;
  t: Target;
  currency: string;
  onChange: () => void;
  lit: boolean;
}) {
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (lit) ref.current?.scrollIntoView?.({ block: "center" });
  }, [lit]);
  const drop = useAction(() => api.delete(bpath(bid, `/strategy/objectives/${t.id}`)), {
    invalidate: touched(bid),
    success: "Target dropped",
  });
  const state = t.would_be ?? t.status;
  const home = t.module ? partPath(bid, t.module) : null;
  return (
    <li ref={ref} className={cn("px-5 py-4", lit && "bg-accent")}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
        <p className="min-w-0 text-sm font-medium break-words">{t.title}</p>
        <Pill word={targetWord(state)} />
      </div>
      <p className="mt-0.5 text-[13px] text-muted-foreground">
        {t.label ?? partName(t.module)}, by {formatDay(t.due_date)}
      </p>
      <p className="mt-1.5 text-sm text-foreground/80">{targetSentence(t, currency)}</p>
      {t.progress != null ? (
        <div className="mt-2 max-w-md">
          <Bar share={t.progress} tone={state === "met" ? "good" : "accent"} />
        </div>
      ) : null}
      <div className="mt-2.5 flex flex-wrap items-center gap-x-1 gap-y-1">
        <Button size="sm" onClick={onChange}>
          Change
        </Button>
        <Button
          size="sm"
          variant="ghost"
          loading={drop.isPending}
          onClick={async () => {
            const yes = await ask({
              title: "Drop this target?",
              body: `“${t.title}” stops being tracked and leaves this list.`,
              confirmLabel: "Drop it",
              destructive: true,
            });
            if (yes) drop.mutate();
          }}
        >
          Drop
        </Button>
        {home ? (
          <span className="ms-2 text-[13px]">
            <Go to={home}>Open {partName(t.module)}</Go>
          </span>
        ) : null}
      </div>
    </li>
  );
}

export function TargetsTab({ bid }: { bid: string }) {
  const list = useApi<Targets>(bpath(bid, "/strategy/objectives"));
  const [open] = useParam("open");
  const [form, setForm] = useState<Target | "new" | null>(null);
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setForm("new")}>
      Set a target
    </Button>
  );
  const rows = (items: Target[], currency: string) => (
    <ul className="divide-y divide-border border-t border-border">
      {items.map((t) => (
        <Row key={t.id} bid={bid} t={t} currency={currency} lit={open === t.id} onChange={() => setForm(t)} />
      ))}
    </ul>
  );
  return (
    <>
      <Loaded query={list} rows={3}>
        {({ items, currency }) => {
          const running = items.filter((t) => t.status === "active");
          const over = items.filter((t) => t.status !== "active");
          return (
            <>
              <Section
                title="What we aim for"
                subtitle="Each target follows a number the business keeps by itself. Every Monday it is marked reached or missed."
                action={items.length ? add : undefined}
                flush
              >
                {running.length ? (
                  rows(running, currency)
                ) : (
                  <EmptyState
                    icon={<TargetIcon className="size-5" aria-hidden />}
                    title={items.length ? "No target is running" : "No targets yet"}
                    body="Pick a number that matters, say where it should be and by when. You'll see how close it is every day."
                    action={items.length ? undefined : add}
                  />
                )}
              </Section>
              {over.length ? (
                <Section title="Reached or missed" subtitle="Change the target or the date to run one again." flush>
                  {rows(over, currency)}
                </Section>
              ) : null}
            </>
          );
        }}
      </Loaded>
      {form ? <TargetForm bid={bid} target={form === "new" ? undefined : form} onClose={() => setForm(null)} /> : null}
    </>
  );
}
