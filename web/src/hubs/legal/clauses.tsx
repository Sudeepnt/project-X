/** Standard wording: the terms the business stands behind, which every changed contract is checked against. */
import { BookMarked, Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { FormSheet, Loaded, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import { CopyButton, legalPaths } from "./parts";
import type { Clause } from "./types";

const tag = (key: string) => `{{clause:${key}}}`;
const KEY = /^[a-z0-9_.-]{2,60}$/;
const shortName = (title: string) =>
  title
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 60);

function others(n: number): string | null {
  if (n === 0) return null;
  return n === 1 ? "1 other wording you can accept" : `${n} other wordings you can accept`;
}

export function ClausesTab({ bid }: { bid: string }) {
  const list = useApi<{ items: Clause[] }>(bpath(bid, "/legal/clauses"));
  const [editing, setEditing] = useState<Clause | "new" | null>(null);
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setEditing("new")}>
      Add wording
    </Button>
  );
  return (
    <>
      <Section
        title="Standard wording"
        subtitle="Write each term once. Drop it into a contract by its short name, and every version the other side sends back is checked against it."
        action={add}
        flush
      >
        <Loaded query={list} rows={3}>
          {(d) =>
            d.items.length ? (
              <ul className="divide-y divide-border border-t border-border">
                {d.items.map((c) => (
                  <li key={c.key} className="px-5 py-4">
                    <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
                      <div className="min-w-0">
                        <p className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                          <span className="break-words">{c.title}</span>
                          {c.must_have ? (
                            <Badge tone="accent">In every contract</Badge>
                          ) : (
                            <Badge>Not always needed</Badge>
                          )}
                        </p>
                        <p className="mt-0.5 font-mono text-xs text-muted-foreground break-all">{tag(c.key)}</p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <CopyButton
                          text={tag(c.key)}
                          label="Copy short name"
                          done="Copied. Paste it into a contract's text."
                        />
                        <Button size="sm" onClick={() => setEditing(c)}>
                          Change
                        </Button>
                      </div>
                    </div>
                    <p className="mt-2 line-clamp-3 text-sm text-foreground/80 whitespace-pre-wrap break-words">
                      {c.preferred}
                    </p>
                    {others(c.acceptable.length) ? (
                      <p className="mt-1.5 text-[13px] text-muted-foreground">{others(c.acceptable.length)}</p>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={<BookMarked className="size-5" aria-hidden />}
                title="No standard wording yet"
                body="Write the terms you stand behind once (payment, liability, confidentiality). Every change the other side sends back is checked against them."
                action={add}
              />
            )
          }
        </Loaded>
      </Section>
      <ClauseForm
        bid={bid}
        clause={editing}
        taken={(list.data?.items ?? []).map((c) => c.key)}
        onClose={() => setEditing(null)}
      />
    </>
  );
}

interface Alt {
  id: number;
  text: string;
}
let altNo = 0;

function ClauseForm({
  bid,
  clause,
  taken,
  onClose,
}: {
  bid: string;
  clause: Clause | "new" | null;
  taken: string[];
  onClose: () => void;
}) {
  const existing = clause && clause !== "new" ? clause : null;
  const [title, setTitle] = useState("");
  const [key, setKey] = useState("");
  const [keyTouched, setKeyTouched] = useState(false);
  const [preferred, setPreferred] = useState("");
  const [alts, setAlts] = useState<Alt[]>([]);
  const [must, setMust] = useState(true);
  useEffect(() => {
    if (!clause) return;
    setTitle(existing?.title ?? "");
    setKey(existing?.key ?? "");
    setKeyTouched(false);
    setPreferred(existing?.preferred ?? "");
    setAlts((existing?.acceptable ?? []).map((text) => ({ id: ++altNo, text })));
    setMust(existing?.must_have ?? true);
  }, [clause, existing]);
  const name = existing ? existing.key : keyTouched ? key : shortName(title);
  const clash = !existing && taken.includes(name);
  const nameError = !name
    ? null
    : !KEY.test(name)
      ? "Small letters, numbers, and _ . - only; at least two."
      : clash
        ? "You already have wording with this short name."
        : null;
  const ready = title.trim().length >= 2 && KEY.test(name) && !clash && preferred.trim().length >= 10;
  const save = useAction(
    () =>
      api.put(bpath(bid, `/legal/clauses/${encodeURIComponent(name)}`), {
        key: name,
        title: title.trim(),
        preferred: preferred.trim(),
        acceptable: alts.map((a) => a.text.trim()).filter(Boolean),
        must_have: must,
      }),
    { invalidate: legalPaths(bid), success: existing ? "Wording changed" : "Wording added", onSuccess: onClose },
  );
  return (
    <FormSheet
      open={!!clause}
      onClose={onClose}
      title={existing ? "Change this wording" : "Add standard wording"}
      subtitle={existing ? "Contracts already written keep the words they had." : undefined}
      submit={existing ? "Save changes" : "Add wording"}
      pending={save.isPending}
      disabled={!ready}
      onSubmit={() => save.mutate()}
    >
      <Field label="What it covers">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={200}
            placeholder="Payment terms"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        )}
      </Field>
      <Field
        label="Short name"
        hint={
          existing
            ? "The short name stays as it was made, so contracts that use it keep working."
            : name
              ? `You will type ${tag(name)} to drop this into a contract. It cannot be changed later.`
              : "Made from the title. It cannot be changed later."
        }
        error={nameError}
      >
        {(id) => (
          <Input
            id={id}
            className="font-mono text-sm"
            maxLength={60}
            disabled={!!existing}
            value={name}
            onChange={(e) => {
              setKeyTouched(true);
              setKey(e.target.value.toLowerCase().replace(/\s+/g, "_"));
            }}
          />
        )}
      </Field>
      <Field
        label="Your wording"
        hint="The words you want in the contract."
        error={preferred.trim() && preferred.trim().length < 10 ? "Write the full sentence or paragraph." : null}
      >
        {(id) => (
          <Textarea
            id={id}
            required
            maxLength={20000}
            className="min-h-32"
            value={preferred}
            onChange={(e) => setPreferred(e.target.value)}
          />
        )}
      </Field>
      <fieldset className="space-y-2">
        <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">Other wordings you can accept</legend>
        <p className="text-[13px] text-muted-foreground">
          If the other side changes yours to one of these, it reads as fine instead of being flagged.
        </p>
        {alts.map((a, i) => (
          <div key={a.id} className="flex items-start gap-2">
            <Textarea
              aria-label={`Other wording ${i + 1}`}
              maxLength={20000}
              className="min-h-20"
              value={a.text}
              onChange={(e) => setAlts((old) => old.map((x) => (x.id === a.id ? { ...x, text: e.target.value } : x)))}
            />
            <Button
              size="icon"
              variant="ghost"
              aria-label={`Remove other wording ${i + 1}`}
              onClick={() => setAlts((old) => old.filter((x) => x.id !== a.id))}
            >
              <X className="size-4" aria-hidden />
            </Button>
          </div>
        ))}
        {alts.length < 10 ? (
          <Button
            size="sm"
            icon={<Plus className="size-4" aria-hidden />}
            onClick={() => setAlts((old) => [...old, { id: ++altNo, text: "" }])}
          >
            Add another wording
          </Button>
        ) : null}
      </fieldset>
      <div className="flex items-center justify-between gap-4 rounded-xl bg-muted px-4 py-3">
        <div className="min-w-0">
          <p className="text-sm font-medium">Must be in every contract</p>
          <p className="text-[13px] text-muted-foreground">If a version leaves it out, that is shown as taken out.</p>
        </div>
        <Switch label="Must be in every contract" checked={must} onCheckedChange={setMust} />
      </div>
    </FormSheet>
  );
}
