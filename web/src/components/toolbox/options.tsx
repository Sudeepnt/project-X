/** The form for a tool's options, drawn from what the server says the tool asks for. A new tool needs no screen work. */
import { Field, Input, Select, Switch, Textarea } from "@/components/ui";
import type { OptionSchema, Tool } from "./types";
import { choiceWord } from "./words";

export type Values = Record<string, unknown>;

export function defaults(tool: Tool): Values {
  const out: Values = {};
  for (const [name, p] of Object.entries(tool.options.properties ?? {})) {
    if (p.default !== undefined && p.default !== null) out[name] = p.default;
  }
  return out;
}

/** Asked now? An option can wait on another one's value. */
export function shown(p: OptionSchema, values: Values): boolean {
  if (!p.when) return true;
  return Object.entries(p.when).every(([other, wanted]) =>
    Array.isArray(wanted) ? wanted.includes(values[other]) : values[other] === wanted,
  );
}

/** What is sent: only what is asked for now, and nothing left empty that has a default on the server. */
export function sent(tool: Tool, values: Values): Values {
  const out: Values = {};
  for (const [name, p] of Object.entries(tool.options.properties ?? {})) {
    const v = values[name];
    if (!shown(p, values) || v === undefined || v === null) continue;
    if (v === "" && !(tool.options.required ?? []).includes(name) && p.type !== "string") continue;
    out[name] = v;
  }
  return out;
}

/** The first thing still missing, in words, or null when the form can go. */
export function missing(tool: Tool, values: Values): string | null {
  for (const name of tool.options.required ?? []) {
    const p = tool.options.properties?.[name];
    if (!p || !shown(p, values)) continue;
    const v = values[name];
    if (v === undefined || v === null || v === "") return `Fill in “${p.title ?? name}”.`;
  }
  return null;
}

function One({ name, p, value, set }: { name: string; p: OptionSchema; value: unknown; set: (v: unknown) => void }) {
  const label = p.title ?? name;
  if (p.type === "boolean")
    return (
      <div className="flex items-center justify-between gap-4 rounded-lg border border-border px-3 py-2.5">
        <span className="text-sm">{label}</span>
        <Switch checked={!!value} onCheckedChange={set} label={label} />
      </div>
    );
  return (
    <Field label={label} hint={p.description}>
      {(id) =>
        p.enum ? (
          <Select id={id} value={String(value ?? "")} onChange={(e) => set(e.target.value)}>
            {p.enum.map((choice) => (
              <option key={choice} value={choice}>
                {choiceWord(choice)}
              </option>
            ))}
          </Select>
        ) : p.long ? (
          <Textarea
            id={id}
            rows={6}
            value={String(value ?? "")}
            maxLength={p.maxLength}
            onChange={(e) => set(e.target.value)}
          />
        ) : p.type === "integer" || p.type === "number" ? (
          <Input
            id={id}
            type="number"
            inputMode={p.type === "integer" ? "numeric" : "decimal"}
            step={p.type === "integer" ? 1 : "any"}
            min={p.minimum}
            max={p.maximum}
            value={value === undefined || value === null ? "" : String(value)}
            onChange={(e) => set(e.target.value === "" ? "" : Number(e.target.value))}
          />
        ) : (
          <Input
            id={id}
            type={
              p.secret
                ? "password"
                : p.format === "date"
                  ? "date"
                  : p.format === "date-time"
                    ? "datetime-local"
                    : "text"
            }
            autoComplete={p.secret ? "new-password" : "off"}
            value={String(value ?? "")}
            maxLength={p.maxLength}
            onChange={(e) => set(e.target.value)}
          />
        )
      }
    </Field>
  );
}

export function OptionsForm({ tool, values, onChange }: { tool: Tool; values: Values; onChange: (v: Values) => void }) {
  const asked = Object.entries(tool.options.properties ?? {}).filter(([, p]) => shown(p, values));
  if (!asked.length) return null;
  return (
    <div className="space-y-4">
      {asked.map(([name, p]) => (
        <One key={name} name={name} p={p} value={values[name]} set={(v) => onChange({ ...values, [name]: v })} />
      ))}
    </div>
  );
}
