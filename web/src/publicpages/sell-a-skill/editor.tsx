/** Write one skill, in a form or as a file, check it, and save it. */
import { ArrowLeft, CheckCircle2 } from "lucide-react";
import { useState } from "react";
import { Loaded, Section } from "@/components/kit";
import { Button, Card, EmptyState, PageHeader, Segmented, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/queries";
import { SkillForm } from "./form";
import type { Checked, Kit, Listing, Manifest, Mine } from "./types";
import { empty, keyFrom, MARKET, ME, problemWord, withTests } from "./words";

/** The file as it is written, or null while it isn't one yet. */
function read(text: string): Manifest | null {
  try {
    const m = JSON.parse(text);
    return m && typeof m === "object" && !Array.isArray(m) ? (m as Manifest) : null;
  } catch {
    return null;
  }
}

/** As it is typed in the form: a space after each comma. It is taken out again when the skill is sent. */
const forForm = (m: Manifest): Manifest => ({ ...m, tools: (m.tools ?? []).map((t, i) => (i ? ` ${t.trim()}` : t)) });

export function Editor({ mine, skill, onBack }: { mine: Mine; skill?: Listing; onBack: () => void }) {
  const kit = useApi<Kit>(`${MARKET}/kit`);
  const start = forForm({ ...empty(mine.partner.slug), ...(skill?.manifest ?? {}) });
  const [m, setM] = useState<Manifest>(start);
  const [price, setPrice] = useState<number | null>(skill?.versions[0]?.price_minor ?? skill?.price_minor ?? 0);
  const [mode, setMode] = useState<"form" | "file">("form");
  const [text, setText] = useState("");
  const [result, setResult] = useState<Checked | null>(null);
  const [dirty, setDirty] = useState(false);

  const file = mode === "file" ? read(text) : null;
  /** What would be sent now. The form names the skill and writes its tests; a file is sent as it is. */
  const now = (): Manifest | null =>
    mode === "file" ? file : withTests({ ...m, key: skill?.key ?? keyFrom(mine.partner.slug, m.title) });

  const check = useAction((body: Manifest) => api.post<Checked>(`${MARKET}/kit/check`, { manifest: body }), {
    onSuccess: setResult,
  });
  const save = useAction(
    (body: Manifest) => api.post(`${MARKET}/listings`, { manifest: body, price_minor: price ?? 0 }),
    { invalidate: [ME], success: "Saved", onSuccess: onBack },
  );
  const change = (next: Manifest) => {
    setM(next);
    setDirty(true);
    setResult(null);
  };
  const swap = (to: "form" | "file") => {
    if (to === "file") setText(JSON.stringify(now() ?? m, null, 2));
    else if (file) setM(forForm({ ...empty(mine.partner.slug), ...file }));
    setMode(to);
  };
  const leave = async () => {
    if (
      !dirty ||
      (await ask({
        title: "Leave without saving?",
        body: "What you wrote since the last save is lost.",
        confirmLabel: "Leave",
        cancelLabel: "Stay here",
        destructive: true,
      }))
    )
      onBack();
  };
  const named = mode === "file" ? !!file : m.title.trim().length >= 3;
  const back = (
    <Button
      variant="ghost"
      size="sm"
      className="mb-3"
      icon={<ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />}
      onClick={leave}
    >
      Your skills
    </Button>
  );
  if (skill?.versions[0]?.status === "in_review")
    return (
      <div>
        {back}
        <Card>
          <EmptyState title="We are reading this one" body="You can change it again once you have our answer." />
        </Card>
      </div>
    );
  return (
    <div>
      {back}
      <PageHeader
        title={skill ? skill.title : "A new skill"}
        subtitle={
          skill?.live_version
            ? "Businesses that have it keep the version they added. Everyone else sees your changes once we say yes."
            : "Save it whenever you like. Businesses see it only after you send it and we say yes."
        }
        actions={
          <Segmented
            value={mode}
            onChange={swap}
            options={[
              { value: "form", label: "Fill in a form" },
              { value: "file", label: "Write a file" },
            ]}
          />
        }
      />
      <Loaded query={kit}>
        {(k) =>
          mode === "form" ? (
            <SkillForm
              kit={k}
              m={m}
              onChange={change}
              price={price}
              onPrice={(p) => {
                setPrice(p);
                setDirty(true);
              }}
            />
          ) : (
            <Section
              title="The skill as a file"
              subtitle="In JSON, for people who write these often. “How it works” has the full list of names to use. The price is set in the form."
            >
              <Textarea
                aria-label="The skill as a file"
                spellCheck={false}
                className="min-h-96 font-mono text-[13px]"
                value={text}
                onChange={(e) => {
                  setText(e.target.value);
                  setDirty(true);
                  setResult(null);
                }}
              />
              {file ? null : (
                <p role="alert" className="mt-2 text-[13px] text-destructive">
                  This isn't complete JSON yet: look for a missing comma, quote or bracket.
                </p>
              )}
            </Section>
          )
        }
      </Loaded>
      <div role="status">
        {result ? (
          <Card className="mb-5 px-5 py-4 text-sm">
            {result.ok ? (
              <p className="flex items-center gap-2 font-medium">
                <CheckCircle2 className="size-5 text-success" aria-hidden /> Everything is in order. Save it, then send
                it to us.
              </p>
            ) : (
              <>
                <p className="font-medium">
                  {result.problems.length === 1
                    ? "One thing to put right:"
                    : `${result.problems.length} things to put right:`}
                </p>
                <ul className="mt-1 list-disc space-y-0.5 ps-5 text-foreground/80">
                  {result.problems.map((p) => (
                    <li key={p} className="break-words">
                      {problemWord(p)}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </Card>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center justify-end gap-3">
        {named ? null : (
          <p className="text-[13px] text-muted-foreground">
            {mode === "file" ? "Finish the file to save it." : "Give it a name to save it."}
          </p>
        )}
        <Button
          disabled={!named}
          loading={check.isPending}
          onClick={() => {
            const body = now();
            if (body) check.mutate(body);
          }}
        >
          Check it
        </Button>
        <Button
          variant="primary"
          disabled={!named}
          loading={save.isPending}
          onClick={() => {
            const body = now();
            if (body) save.mutate(body);
          }}
        >
          Save
        </Button>
      </div>
    </div>
  );
}
