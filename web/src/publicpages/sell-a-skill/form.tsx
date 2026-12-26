/** The skill as a form: what it is, its steps, when it acts, how it is judged, and dates for one country. */
import { useMemo } from "react";
import { MoneyInput, Section } from "@/components/kit";
import { Field, Input, Select, Textarea } from "@/components/ui";
import { sentence } from "@/lib/format";
import { countries } from "@/lib/world";
import { Rules } from "./rules";
import { EventSelect, Triggers } from "./triggers";
import type { Kit, Manifest } from "./types";
import { expertWord } from "./words";

const lines = (text: string) => text.split("\n");

export function SkillForm({
  kit,
  m,
  onChange,
  price,
  onPrice,
}: {
  kit: Kit;
  m: Manifest;
  onChange: (m: Manifest) => void;
  price: number | null;
  onPrice: (minor: number | null) => void;
}) {
  const places = useMemo(() => countries(), []);
  const set = (part: Partial<Manifest>) => onChange({ ...m, ...part });
  return (
    <div>
      <Section title="What it is">
        <div className="space-y-4">
          <Field label="Name">
            {(id) => <Input id={id} maxLength={200} value={m.title} onChange={(e) => set({ title: e.target.value })} />}
          </Field>
          <Field label="What it does for a business" hint="Owners read this before they add it.">
            {(id) => (
              <Textarea
                id={id}
                maxLength={4000}
                value={m.description ?? ""}
                onChange={(e) => set({ description: e.target.value })}
              />
            )}
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Department">
              {(id) => (
                <Select id={id} value={m.module} onChange={(e) => set({ module: e.target.value })}>
                  <option value="">Choose one</option>
                  {kit.departments.map((d) => (
                    <option key={d.key} value={d.key}>
                      {d.title}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Which run of work it helps" hint="From where it starts to where it ends.">
              {(id) => (
                <Select id={id} value={m.loop} onChange={(e) => set({ loop: e.target.value })}>
                  <option value="">Choose one</option>
                  {kit.loops.map((l) => (
                    <option key={l} value={l}>
                      {sentence(l)}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Price a month" hint="In US dollars. Leave it at 0 to give it away.">
              {(id) => <MoneyInput id={id} value={price} onChange={onPrice} currency="USD" />}
            </Field>
            <Field label="Country" hint="Only if it is for one country.">
              {(id) => (
                <Select
                  id={id}
                  value={m.country ?? ""}
                  onChange={(e) =>
                    set(
                      e.target.value
                        ? { country: e.target.value }
                        : { country: null, handshake: null, compliance_rules: [] },
                    )
                  }
                >
                  <option value="">Any country</option>
                  {places.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          </div>
        </div>
      </Section>

      <Section title="How it works">
        <div className="space-y-4">
          <Field label="Its steps" hint="One on each line, three or more, each a whole sentence.">
            {(id) => (
              <Textarea
                id={id}
                className="min-h-28"
                value={m.playbook.join("\n")}
                onChange={(e) => set({ playbook: lines(e.target.value) })}
              />
            )}
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="How to tell it does well" hint="One number, such as questions answered by an article.">
              {(id) => (
                <Input
                  id={id}
                  maxLength={200}
                  value={m.graded_by}
                  onChange={(e) => set({ graded_by: e.target.value })}
                />
              )}
            </Field>
            <Field label="The work is done when" hint="This has to show up in the business's own records.">
              {(id) => (
                <EventSelect
                  id={id}
                  kit={kit}
                  value={m.proofs[0]?.event ?? ""}
                  onChange={(event) => set({ proofs: event ? [{ event }, ...m.proofs.slice(1)] : m.proofs.slice(1) })}
                />
              )}
            </Field>
            <Field label="What it works with" hint="Optional, with commas between them." className="sm:col-span-2">
              {(id) => (
                <Input
                  id={id}
                  value={(m.tools ?? []).join(",")}
                  onChange={(e) => set({ tools: e.target.value ? e.target.value.split(",") : [] })}
                />
              )}
            </Field>
          </div>
        </div>
      </Section>

      <Triggers kit={kit} triggers={m.triggers ?? []} onChange={(triggers) => set({ triggers })} />

      {m.country ? (
        <Section
          title="For this country"
          subtitle="Dates of returns and payments go into the calendar of a business that adds this."
        >
          <Field label="Who can take over" hint="The kind of licensed expert a business is sent to.">
            {(id) => (
              <Select id={id} value={m.handshake ?? ""} onChange={(e) => set({ handshake: e.target.value || null })}>
                <option value="">Choose one</option>
                {kit.professionals.map((p) => (
                  <option key={p} value={p}>
                    {expertWord(p)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Rules rules={m.compliance_rules ?? []} onChange={(compliance_rules) => set({ compliance_rules })} />
        </Section>
      ) : null}
    </div>
  );
}
