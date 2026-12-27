/** Everything marketing can do for you, in one sentence each: on or off, how it behaves, and what it still needs. */
import { ChevronDown } from "lucide-react";
import { useEffect, useState } from "react";
import { Loaded, Section } from "@/components/kit";
import { Button, Field, Input, Select, Switch } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { gpath, useAction, useApi } from "@/lib/queries";
import { connectPath, placeOf } from "./links";
import { Go, Note, Pill } from "./parts";
import type { Ability, Setting } from "./types";
import { abilityWord, choiceWord, connectedWords } from "./words";

export function SwitchesTab({ bid }: { bid: string }) {
  const q = useApi<{ items: Ability[] }>(gpath(bid, "/powers"));
  return (
    <Section
      title="What marketing can do for you"
      subtitle="Turn off what you don't want. Open one to see what it does and how it behaves."
      flush
    >
      <Loaded query={q} rows={6}>
        {(d) => (
          <ul className="divide-y divide-border border-t border-border">
            {d.items.map((p) => (
              <One key={p.key} bid={bid} p={p} />
            ))}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}

function One({ bid, p }: { bid: string; p: Ability }) {
  const [open, setOpen] = useState(false);
  const path = gpath(bid, "/powers");
  const flip = useAction((on: boolean) => api.patch(`${path}/${p.key}`, { enabled: on }), {
    invalidate: [path],
    success: p.enabled ? `${p.title} is off` : `${p.title} is on`,
  });
  const change = async (on: boolean) => {
    if (
      on ||
      (await ask({
        title: `Turn off ${p.title.toLowerCase()}?`,
        body: "It stops working on its own from now. Everything you have stays, and you can turn it on again.",
        confirmLabel: "Turn off",
      }))
    )
      flip.mutate(on);
  };
  return (
    <li className="px-5 py-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-medium">{p.title}</h3>
            {p.status === "ready" || p.status === "off" ? null : <Pill word={abilityWord(p.status)} />}
          </div>
          <p className="mt-0.5 text-sm text-foreground/80">{p.summary}</p>
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            className="mt-1.5 inline-flex items-center gap-1 text-[13px] font-medium text-link"
          >
            {open ? "Show less" : p.status === "needs_setup" ? "See what it needs" : "Details and settings"}
            <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} aria-hidden />
          </button>
        </div>
        {p.can_turn_off ? (
          <Switch checked={p.enabled} onCheckedChange={change} disabled={flip.isPending} label={p.title} />
        ) : (
          <span className="shrink-0 pt-0.5 text-[13px] text-muted-foreground">Always on</span>
        )}
      </div>
      {open ? <Details bid={bid} p={p} /> : null}
    </li>
  );
}

function Details({ bid, p }: { bid: string; p: Ability }) {
  const place = placeOf(bid, p.endpoints);
  return (
    <div className="mt-4 space-y-5 rounded-xl bg-muted p-4 text-sm">
      <ul className="list-disc space-y-1 ps-5 text-foreground/80">
        {p.does.map((d) => (
          <li key={d}>{d}</li>
        ))}
      </ul>
      {p.needs.length ? (
        <div>
          <h4 className="mb-1.5 text-[13px] font-medium text-foreground/80">What it works with</h4>
          <ul className="space-y-2.5">
            {p.needs.map((n) => (
              <li key={`${n.kind}-${n.label}`} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
                <span className="min-w-0 flex-1 basis-60">
                  <span className="font-medium">{n.label}</span>
                  <span className="block text-[13px] text-muted-foreground">{n.why}</span>
                </span>
                {n.connected.length ? (
                  <span className="text-[13px] text-success">Connected: {connectedWords(n)}</span>
                ) : (
                  <Go to={connectPath(bid, n.kind)}>{n.required ? "Connect it" : "Connect it if you like"}</Go>
                )}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {p.settings.length ? <Settings bid={bid} p={p} /> : null}
      {place ? (
        <p>
          <Go to={place.to}>Open {place.title}</Go>
        </p>
      ) : null}
    </div>
  );
}

/** What a person typed, and what the server is sent. A share is shown as a percentage. */
const share = (s: Setting) => s.type === "float" && s.maximum != null && s.maximum <= 1;
const shown = (s: Setting): string => {
  if (s.value == null) return "";
  if (Array.isArray(s.value)) return s.value.join(", ");
  return share(s) ? String(Math.round(Number(s.value) * 100)) : String(s.value);
};
const HOUR = (n: number) => Number.isInteger(n) && n >= 0 && n <= 23;
const hoursOf = (t: string) =>
  t
    .split(/[\s,]+/)
    .filter(Boolean)
    .map(Number);

function read(s: Setting, text: string): { ok: boolean; value?: unknown; why?: string } {
  if (s.type === "hours") {
    const h = hoursOf(text);
    return h.length && h.every(HOUR)
      ? { ok: true, value: [...new Set(h)].sort((a, b) => a - b) }
      : { ok: false, why: "Write hours from 0 to 23, with commas between them." };
  }
  if (s.type === "int" || s.type === "float") {
    const n = Number(text);
    const k = share(s) ? 100 : 1;
    const low = s.minimum == null ? null : s.minimum * k;
    const high = s.maximum == null ? null : s.maximum * k;
    const bad =
      !text.trim() ||
      Number.isNaN(n) ||
      (s.type === "int" && !Number.isInteger(n)) ||
      (low != null && n < low) ||
      (high != null && n > high);
    if (!bad) return { ok: true, value: n / k };
    if (low != null && high != null) return { ok: false, why: `Between ${low} and ${high}.` };
    return { ok: false, why: low != null ? `At least ${low}.` : "Write a number." };
  }
  return { ok: true, value: text.trim() };
}

function Settings({ bid, p }: { bid: string; p: Ability }) {
  const path = gpath(bid, "/powers");
  const [draft, setDraft] = useState<Record<string, string | boolean>>({});
  // biome-ignore lint/correctness/useExhaustiveDependencies: start again only when the saved values change
  useEffect(() => setDraft({}), [JSON.stringify(p.settings.map((s) => s.value))]);
  const keep = useAction((settings: Record<string, unknown>) => api.patch(`${path}/${p.key}`, { settings }), {
    invalidate: [path],
    success: "Saved",
  });
  const asked = p.settings.filter((s) => s.path in draft);
  const answers = asked.map((s) => {
    const v = draft[s.path];
    return { s, ...(typeof v === "boolean" ? { ok: true, value: v } : read(s, v ?? "")) };
  });
  const wrong = answers.some((a) => !a.ok);
  return (
    <div className="space-y-4">
      <h4 className="text-[13px] font-medium text-foreground/80">How it behaves</h4>
      {p.settings.map((s) => {
        const v = draft[s.path];
        const set = (x: string | boolean) => setDraft({ ...draft, [s.path]: x });
        if (s.type === "bool") {
          const on = typeof v === "boolean" ? v : s.value === true;
          return (
            <div key={s.path} className="flex items-center justify-between gap-4">
              <span className="min-w-0">
                <span className="block font-medium">{s.label}</span>
                {s.hint ? <span className="block text-[13px] text-muted-foreground">{s.hint}</span> : null}
              </span>
              <Switch checked={on} onCheckedChange={set} label={s.label} />
            </div>
          );
        }
        const text = typeof v === "string" ? v : shown(s);
        const problem = typeof v === "string" ? read(s, v) : null;
        return (
          <Field
            key={s.path}
            label={share(s) ? `${s.label} (%)` : s.label}
            hint={s.hint || undefined}
            error={problem && !problem.ok ? problem.why : null}
          >
            {(id) =>
              s.type === "choice" ? (
                <Select id={id} value={text} onChange={(e) => set(e.target.value)}>
                  {s.choices.map((c) => (
                    <option key={c} value={c}>
                      {choiceWord(c)}
                    </option>
                  ))}
                </Select>
              ) : (
                <Input
                  id={id}
                  className="max-w-60"
                  maxLength={120}
                  value={text}
                  onChange={(e) => set(e.target.value)}
                />
              )
            }
          </Field>
        );
      })}
      {asked.length ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="primary"
            disabled={wrong}
            loading={keep.isPending}
            onClick={() => keep.mutate(Object.fromEntries(answers.map((a) => [a.s.path, a.value])))}
          >
            Save
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setDraft({})}>
            Cancel
          </Button>
        </div>
      ) : null}
      {p.enabled ? null : <Note>This is off, so these take effect once you turn it on.</Note>}
    </div>
  );
}
