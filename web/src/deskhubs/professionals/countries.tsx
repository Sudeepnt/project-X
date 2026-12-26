/** Per country: has a lawyer there confirmed how we may work with professionals, and what they said. */
import { useState } from "react";
import { DataTable, FormSheet, Loaded, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDay, formatNumber, sentence } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import { countryName } from "./words";

const PATH = "/api/v1/desk/country-structures";

interface Structure {
  country: string;
  status: string;
  counsel: string;
  confirmed_on: string | null;
  fee_model: string;
  liability_note: string;
  notes: string;
}
interface Use {
  country: string;
  structure: string;
  verified_professionals: number;
  engagements: number;
  serving_without_confirmation: boolean;
}
interface Answer {
  default_structure: string;
  items: Structure[];
  countries: Use[];
}
interface Row extends Partial<Use> {
  country: string;
  known: Structure | null;
}

/** Every country with an answer, a professional or a case; the ones working without an answer first. */
function rowsOf(a: Answer): Row[] {
  const codes = [...new Set([...a.countries.map((c) => c.country), ...a.items.map((i) => i.country)])];
  return codes
    .map((country) => ({
      ...a.countries.find((c) => c.country === country),
      country,
      known: a.items.find((i) => i.country === country) ?? null,
    }))
    .sort(
      (x, y) =>
        Number(!!y.serving_without_confirmation) - Number(!!x.serving_without_confirmation) ||
        countryName(x.country).localeCompare(countryName(y.country)),
    );
}

function AnswerBadge({ row }: { row: Row }) {
  const status = row.known?.status ?? "unreviewed";
  if (status === "confirmed") return <Badge tone="good">Confirmed</Badge>;
  if (status === "rejected") return <Badge tone="critical">Not allowed this way</Badge>;
  if (status !== "unreviewed") return <Badge>{sentence(status)}</Badge>;
  return row.serving_without_confirmation ? (
    <Badge tone="warning">In use, no lawyer asked</Badge>
  ) : (
    <Badge>No answer yet</Badge>
  );
}

export function CountriesTab() {
  const list = useApi<Answer>(PATH);
  const [editing, setEditing] = useState<Row | "new" | null>(null);
  return (
    <>
      <Section
        title="What a lawyer said, country by country"
        subtitle="Who bills whom, and who answers for what, must hold under each country's law before we work there."
        flush
        action={<Button onClick={() => setEditing("new")}>Add a country</Button>}
      >
        <Loaded query={list}>
          {(a) => (
            <DataTable
              label="Countries"
              rows={rowsOf(a)}
              rowKey={(r) => r.country}
              onRowClick={setEditing}
              empty={
                <EmptyState
                  title="No country yet"
                  body="Write down what a lawyer confirmed for the first country with professionals."
                />
              }
              columns={[
                {
                  header: "Country",
                  cell: (r) => <span className="font-medium">{countryName(r.country)}</span>,
                },
                { header: "Answer", cell: (r) => <AnswerBadge row={r} /> },
                {
                  header: "Lawyer",
                  cell: (r) =>
                    r.known?.counsel
                      ? r.known.confirmed_on
                        ? `${r.known.counsel}, ${formatDay(r.known.confirmed_on)}`
                        : r.known.counsel
                      : "—",
                },
                {
                  header: "Professionals",
                  align: "right",
                  cell: (r) => formatNumber(r.verified_professionals ?? 0),
                },
                { header: "Cases", align: "right", cell: (r) => formatNumber(r.engagements ?? 0) },
              ]}
            />
          )}
        </Loaded>
      </Section>
      {list.data ? (
        <Section title="How it works unless a country needs it different">
          <p className="text-[15px] leading-relaxed">{list.data.default_structure}</p>
        </Section>
      ) : null}
      {editing && list.data ? (
        <CountrySheet
          key={editing === "new" ? "new" : editing.country}
          row={editing === "new" ? null : editing}
          usual={list.data.default_structure}
          onClose={() => setEditing(null)}
        />
      ) : null}
    </>
  );
}

function CountrySheet({ row, usual, onClose }: { row: Row | null; usual: string; onClose: () => void }) {
  const k = row?.known;
  const [country, setCountry] = useState(row?.country ?? "");
  const [f, setF] = useState({
    status: k?.status ?? "unreviewed",
    counsel: k?.counsel ?? "",
    fee_model: k?.fee_model ?? usual,
    liability_note: k?.liability_note ?? "",
    notes: k?.notes ?? "",
  });
  const code = country.trim().toUpperCase();
  const okCountry = /^[A-Z]{2}$/.test(code);
  const needsLawyer = f.status === "confirmed" && !f.counsel.trim();
  const save = useAction(() => api.put(`${PATH}/${code}`, f), {
    invalidate: [PATH],
    success: "Saved",
    onSuccess: onClose,
  });
  const set = (key: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [key]: e.target.value });
  return (
    <FormSheet
      open
      onClose={onClose}
      title={row ? countryName(row.country) : "Add a country"}
      subtitle="Keep what the lawyer wrote close to their own words."
      submit="Save"
      pending={save.isPending}
      disabled={!okCountry || needsLawyer}
      onSubmit={() => save.mutate()}
    >
      {row ? null : (
        <Field label="Country" hint={okCountry ? countryName(code) : "Its two letters, as in a web address."}>
          {(id) => (
            <Input
              id={id}
              maxLength={2}
              autoComplete="off"
              className="uppercase"
              value={country}
              onChange={(e) => setCountry(e.target.value.replace(/[^a-z]/gi, ""))}
            />
          )}
        </Field>
      )}
      <Field label="What did the lawyer say?">
        {(id) => (
          <Select id={id} value={f.status} onChange={set("status")}>
            <option value="unreviewed">Nobody has answered yet</option>
            <option value="confirmed">It is fine to work this way</option>
            <option value="rejected">It is not allowed this way</option>
          </Select>
        )}
      </Field>
      <Field label="Which lawyer" error={needsLawyer ? "Say who confirmed it." : null}>
        {(id) => <Input id={id} maxLength={200} value={f.counsel} onChange={set("counsel")} />}
      </Field>
      <Field label="Who bills whom">
        {(id) => (
          <Textarea id={id} className="min-h-28" maxLength={4000} value={f.fee_model} onChange={set("fee_model")} />
        )}
      </Field>
      <Field label="Who answers for what">
        {(id) => (
          <Textarea
            id={id}
            className="min-h-16"
            maxLength={4000}
            value={f.liability_note}
            onChange={set("liability_note")}
          />
        )}
      </Field>
      <Field
        label="Anything else"
        hint="What a professional is called there, which licence counts, where to look it up."
      >
        {(id) => <Textarea id={id} className="min-h-16" maxLength={4000} value={f.notes} onChange={set("notes")} />}
      </Field>
    </FormSheet>
  );
}
