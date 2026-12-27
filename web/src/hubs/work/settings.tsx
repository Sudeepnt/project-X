/** How we deliver: the quality check, the working week and the cost of an hour. */
import { ArrowDown, ArrowUp, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Loaded, MoneyInput, Section } from "@/components/kit";
import { Button, Field, Input, Switch } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import { refresh, useCurrency } from "./data";
import type { DeliverySettings } from "./types";

const MOST = 20;

export function SettingsTab({ bid }: { bid: string }) {
  const settings = useApi<DeliverySettings>(bpath(bid, "/ops/delivery-settings"));
  return <Loaded query={settings}>{(s) => <SettingsForm bid={bid} saved={s} />}</Loaded>;
}

function SettingsForm({ bid, saved }: { bid: string; saved: DeliverySettings }) {
  const own = useCurrency(bid);
  const currency = saved.currency ?? own ?? "";
  const [gate, setGate] = useState(saved.quality_gate);
  const [lines, setLines] = useState(saved.quality_checklist);
  const [line, setLine] = useState("");
  const [week, setWeek] = useState(String(saved.weekly_hours));
  const [cost, setCost] = useState<number | null>(saved.default_cost_per_hour_minor);
  // What was saved (by this form or by someone else) is what the form shows.
  useEffect(() => {
    setGate(saved.quality_gate);
    setLines(saved.quality_checklist);
    setWeek(String(saved.weekly_hours));
    setCost(saved.default_cost_per_hour_minor);
  }, [saved]);
  const weekly = /^\d+$/.test(week.trim()) ? Number(week.trim()) : null;
  const weekOk = weekly !== null && weekly >= 1 && weekly <= 80;
  const changed =
    gate !== saved.quality_gate ||
    weekly !== saved.weekly_hours ||
    (cost ?? 0) !== saved.default_cost_per_hour_minor ||
    lines.join("\n") !== saved.quality_checklist.join("\n");
  // The server replaces all four values at once, so all four are always sent.
  const save = useAction(
    () =>
      api.put(bpath(bid, "/ops/delivery-settings"), {
        quality_gate: gate,
        quality_checklist: lines,
        weekly_hours: weekly,
        default_cost_per_hour_minor: cost ?? 0,
      }),
    { invalidate: refresh(bid, "/ops/delivery-settings", "/ops/projects", "/ops/capacity"), success: "Saved" },
  );
  const move = (i: number, by: number) => {
    const next = [...lines];
    const [item] = next.splice(i, 1);
    if (item === undefined) return;
    next.splice(i + by, 0, item);
    setLines(next);
  };
  const add = () => {
    const text = line.trim();
    if (!text || lines.includes(text) || lines.length >= MOST) return;
    setLines([...lines, text]);
    setLine("");
  };
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (weekOk && lines.length && !save.isPending) save.mutate();
      }}
    >
      <Section
        title="Quality check"
        subtitle="A short list someone goes through before a key step is handed to the customer."
      >
        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-sm font-medium">A key step needs a passed check before it is marked done</p>
            <p className="text-[13px] text-muted-foreground">
              Switched off, the check can still be filled in, but it does not hold a step back.
            </p>
          </div>
          <Switch checked={gate} onCheckedChange={setGate} label="A key step needs a passed check" />
        </div>
        <h3 className="mt-5 mb-2 text-[13px] font-semibold text-foreground/80">What is checked</h3>
        <ol className="divide-y divide-border rounded-xl ring-1 ring-border">
          {lines.map((l, i) => (
            <li key={l} className="flex items-center gap-2 px-3.5 py-2">
              <span className="min-w-0 flex-1 text-sm">{l}</span>
              <Button
                size="icon"
                variant="ghost"
                aria-label={`Move up: ${l}`}
                disabled={i === 0}
                onClick={() => move(i, -1)}
              >
                <ArrowUp className="size-4" />
              </Button>
              <Button
                size="icon"
                variant="ghost"
                aria-label={`Move down: ${l}`}
                disabled={i === lines.length - 1}
                onClick={() => move(i, 1)}
              >
                <ArrowDown className="size-4" />
              </Button>
              <Button
                size="icon"
                variant="ghost"
                aria-label={`Remove: ${l}`}
                onClick={() => setLines(lines.filter((x) => x !== l))}
              >
                <X className="size-4" />
              </Button>
            </li>
          ))}
          {!lines.length ? (
            <li className="px-3.5 py-3 text-[13px] text-destructive">Add at least one line to check.</li>
          ) : null}
        </ol>
        {lines.length < MOST ? (
          <div className="mt-3 flex flex-wrap items-end gap-2">
            <Field label="Add a line" className="min-w-0 flex-1 basis-64">
              {(id) => (
                <Input
                  id={id}
                  value={line}
                  maxLength={200}
                  placeholder="Checked by a second person"
                  onChange={(e) => setLine(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      add();
                    }
                  }}
                />
              )}
            </Field>
            <Button onClick={add} disabled={!line.trim() || lines.includes(line.trim())} className="h-10">
              Add line
            </Button>
          </div>
        ) : (
          <p className="mt-3 text-[13px] text-muted-foreground">That is the most a checklist can hold.</p>
        )}
      </Section>

      <Section title="Time" subtitle="Used to work out who is free each week and what a job's time cost.">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="Hours in a working week"
            error={week.trim() && !weekOk ? "Between 1 and 80." : null}
            hint="Each person's week, before time off."
          >
            {(id) => (
              <Input id={id} inputMode="numeric" value={week} onChange={(e) => setWeek(e.target.value)} required />
            )}
          </Field>
          <Field
            label="Cost of an hour when a person has none"
            hint="Used for people with no salary or hourly rate on record."
          >
            {(id) => <MoneyInput id={id} value={cost} onChange={setCost} currency={currency} />}
          </Field>
        </div>
      </Section>

      <div className="flex flex-wrap items-center justify-end gap-3">
        <p className="text-[13px] text-muted-foreground">
          {changed ? "You have changes that are not saved." : "Nothing to save."}
        </p>
        <Button
          type="submit"
          variant="primary"
          loading={save.isPending}
          disabled={!changed || !weekOk || !lines.length}
        >
          Save how we deliver
        </Button>
      </div>
    </form>
  );
}
