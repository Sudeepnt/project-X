/** Settings for this area: when agreements are drafted, the business's own wording, and which starter deadlines apply. */
import { Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Loaded, MoneyInput, Section } from "@/components/kit";
import { Button, EmptyState, Field, Input, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import { inRange, legalPaths, Notice, NumberInput, Reading } from "./parts";
import type { LegalSettings, Rules } from "./types";
import { areaWord, templateName, whenWords } from "./words";

/** Every opening bracket has its closing one, and none sits inside another. */
function bracketsOk(text: string): boolean {
  let open = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === "{" && text[i + 1] === "{") i++;
    else if (ch === "}" && text[i + 1] === "}" && !open) i++;
    else if (ch === "{") {
      if (open) return false;
      open = true;
    } else if (ch === "}") {
      if (!open) return false;
      open = false;
    }
  }
  return !open;
}

function ContractSettings({ bid, currency, s }: { bid: string; currency: string | undefined; s: LegalSettings }) {
  const [min, setMin] = useState<number | null>(s.contract_min_value_minor);
  const [notice, setNotice] = useState(String(s.renewal_notice_days));
  const [access, setAccess] = useState<string[]>(s.standard_access);
  const [fresh, setFresh] = useState("");
  const [templates, setTemplates] = useState<Record<string, string>>(s.templates);
  const [showing, setShowing] = useState<string | null>(null);
  // What was saved becomes the new starting point.
  useEffect(() => {
    setMin(s.contract_min_value_minor);
    setNotice(String(s.renewal_notice_days));
    setAccess(s.standard_access);
    setTemplates(s.templates);
  }, [s]);
  const kinds = Object.keys(s.default_templates ?? s.templates);
  const cleaned = Object.fromEntries(Object.entries(templates).filter(([, v]) => v.trim()));
  const changes: Record<string, unknown> = {};
  if ((min ?? 0) !== s.contract_min_value_minor) changes.contract_min_value_minor = min ?? 0;
  if (inRange(notice, 1, 90) && Number(notice) !== s.renewal_notice_days) changes.renewal_notice_days = Number(notice);
  if (JSON.stringify(access) !== JSON.stringify(s.standard_access)) changes.standard_access = access;
  if (JSON.stringify(cleaned) !== JSON.stringify(s.templates)) changes.templates = cleaned;
  const broken = kinds.filter((k) => templates[k]?.trim() && !bracketsOk(templates[k] ?? ""));
  const save = useAction(() => api.put<LegalSettings>(bpath(bid, "/legal/settings"), changes), {
    invalidate: legalPaths(bid),
    success: "Settings saved",
  });
  const addAccess = () => {
    const word = fresh.trim();
    if (word && !access.includes(word) && access.length < 40) setAccess([...access, word]);
    setFresh("");
  };
  const dirty = Object.keys(changes).length > 0;
  return (
    <Section
      title="Contracts"
      subtitle="When agreements are drafted for you, and the words they start from. Only the owner can change these."
    >
      <form
        className="space-y-5"
        onSubmit={(e) => {
          e.preventDefault();
          if (dirty && !broken.length && inRange(notice, 1, 90)) save.mutate();
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          {currency ? (
            <Field
              label="Draft an agreement for deals worth at least"
              hint="0 means every deal you win gets an agreement drafted."
            >
              {(id) => <MoneyInput id={id} currency={currency} value={min} onChange={setMin} />}
            </Field>
          ) : null}
          <Field
            label="Tell me about software and domain renewals this many days ahead"
            error={notice !== "" && !inRange(notice, 1, 90) ? "Between 1 and 90 days." : null}
          >
            {(id) => <NumberInput id={id} min={1} max={90} value={notice} onChange={setNotice} />}
          </Field>
        </div>

        <fieldset>
          <legend className="text-[13px] font-medium text-foreground/80">What every new hire gets</legend>
          <p className="mt-0.5 mb-2 text-[13px] text-muted-foreground">
            Accounts and equipment. Each becomes a set-up task when someone joins, and a task to take it back when they
            leave.
          </p>
          <ul className="flex flex-wrap gap-2">
            {access.map((a) => (
              <li
                key={a}
                className="inline-flex items-center gap-1 rounded-full bg-muted py-1 ps-3 pe-1 text-[13px] text-foreground"
              >
                {a}
                <button
                  type="button"
                  aria-label={`Remove ${a}`}
                  className="rounded-full p-1 text-muted-foreground hover:bg-accent hover:text-foreground"
                  onClick={() => setAccess(access.filter((x) => x !== a))}
                >
                  <X className="size-3.5" aria-hidden />
                </button>
              </li>
            ))}
            {access.length === 0 ? <li className="text-[13px] text-muted-foreground">Nothing yet.</li> : null}
          </ul>
          {access.length < 40 ? (
            <div className="mt-2 flex max-w-sm gap-2">
              <Input
                aria-label="Something every new hire gets"
                placeholder="Door key"
                maxLength={80}
                value={fresh}
                onChange={(e) => setFresh(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    addAccess();
                  }
                }}
              />
              <Button icon={<Plus className="size-4" aria-hidden />} disabled={!fresh.trim()} onClick={addAccess}>
                Add
              </Button>
            </div>
          ) : null}
        </fieldset>

        <fieldset className="space-y-4">
          <legend className="mb-2 text-[13px] font-medium text-foreground/80">The wording drafts start from</legend>
          {s.note ? <Notice className="mb-0">{s.note}</Notice> : null}
          {s.template_blanks ? (
            <div className="rounded-xl bg-muted px-4 py-3 text-[13px] text-foreground/80">
              <p>In your own wording, these blanks are filled in for each contract:</p>
              <ul className="mt-1.5 grid gap-x-6 gap-y-0.5 sm:grid-cols-2">
                {Object.entries(s.template_blanks).map(([blank, means]) => (
                  <li key={blank}>
                    <code className="font-mono text-xs text-foreground">{`{${blank}}`}</code> {means}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {kinds.map((k) => {
            const ours = s.default_templates?.[k];
            const mine = templates[k] ?? "";
            return (
              <Field
                key={k}
                label={templateName(k)}
                error={
                  broken.includes(k)
                    ? "A curly bracket has no partner. Write a blank as {counterparty}, with both brackets."
                    : null
                }
              >
                {(id) => (
                  <div>
                    <Textarea
                      id={id}
                      maxLength={50000}
                      className="min-h-28"
                      placeholder="Leave empty to use the starting wording"
                      value={mine}
                      onChange={(e) => setTemplates({ ...templates, [k]: e.target.value })}
                    />
                    {ours ? (
                      <div className="mt-1.5 flex flex-wrap items-center gap-2">
                        <span className="text-[13px] text-muted-foreground">
                          {mine.trim() ? "Your own wording is used." : "The starting wording is used."}
                        </span>
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-expanded={showing === k}
                          onClick={() => setShowing(showing === k ? null : k)}
                        >
                          {showing === k ? "Hide the starting wording" : "See the starting wording"}
                        </Button>
                        {!mine.trim() ? (
                          <Button size="sm" variant="ghost" onClick={() => setTemplates({ ...templates, [k]: ours })}>
                            Copy it here to change it
                          </Button>
                        ) : (
                          <Button size="sm" variant="ghost" onClick={() => setTemplates({ ...templates, [k]: "" })}>
                            Go back to the starting wording
                          </Button>
                        )}
                      </div>
                    ) : null}
                    {showing === k && ours ? <Reading text={ours} className="mt-2" /> : null}
                  </div>
                )}
              </Field>
            );
          })}
        </fieldset>

        <div className="flex justify-end">
          <Button type="submit" variant="primary" loading={save.isPending} disabled={!dirty || broken.length > 0}>
            Save settings
          </Button>
        </div>
      </form>
    </Section>
  );
}

function StarterRules({ bid, r }: { bid: string; r: Rules }) {
  const off = new Set(r.disabled_rules);
  const save = useAction(
    (disabled: string[]) => api.put(bpath(bid, "/compliance/settings"), { disabled_rules: disabled }),
    { invalidate: legalPaths(bid), success: "Saved" },
  );
  const toggle = (key: string, applies: boolean) => {
    const next = new Set(off);
    if (applies) next.delete(key);
    else next.add(key);
    save.mutate([...next].sort());
  };
  return (
    <Section
      title="Deadlines that apply to you"
      subtitle="The starter calendar for your country. Turn off what your business does not have to do. Only the owner can change these."
      flush
    >
      {r.starter.length ? (
        <>
          <Notice className="mx-5">{r.note}</Notice>
          <ul className="divide-y divide-border border-t border-border">
            {r.starter.map((rule) => (
              <li key={rule.key} className="flex items-center justify-between gap-4 px-5 py-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium break-words">{rule.title}</p>
                  <p className="mt-0.5 text-[13px] text-muted-foreground">
                    {rule.authority ? `${rule.authority} · ` : ""}
                    {areaWord(rule.area)} · {whenWords(rule)}
                  </p>
                </div>
                <Switch
                  label={`${rule.title} applies to us`}
                  checked={!off.has(rule.key)}
                  disabled={save.isPending}
                  onCheckedChange={(v) => toggle(rule.key, v)}
                />
              </li>
            ))}
          </ul>
          <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground">
            Turning one off stops new dates being added. Dates already on your list stay there.
          </p>
        </>
      ) : (
        <EmptyState
          title="No starter calendar for your country yet"
          body="Add the filings and payments your business must make under Deadlines, and they are tracked the same way."
        />
      )}
    </Section>
  );
}

export function SettingsTab({ bid, currency }: { bid: string; currency: string | undefined }) {
  const settings = useApi<LegalSettings>(bpath(bid, "/legal/settings"));
  const rules = useApi<Rules>(bpath(bid, "/compliance/rules"));
  return (
    <>
      <Loaded query={settings} rows={4}>
        {(s) => <ContractSettings bid={bid} currency={currency} s={s} />}
      </Loaded>
      <Loaded query={rules} rows={3}>
        {(r) => <StarterRules bid={bid} r={r} />}
      </Loaded>
    </>
  );
}
