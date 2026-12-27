/** Changes to a contract: every version, what changed in it, and how it compares with the business's standard wording. */
import { GitCompareArrows, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { FormSheet, Loaded, Section } from "@/components/kit";
import { Button, EmptyState, Field, Segmented, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Go, hubPath, legalPaths, Pill, Reading } from "./parts";
import type { Clause, Contract, Version } from "./types";
import { authorWord, verdictMeans, verdictWord, versionWord } from "./words";

/** The changed lines, as the comparison writes them: taken out, put in, and a little of what is around. */
function Changes({ lines }: { lines: string[] }) {
  const shown = lines.filter((l) => !l.startsWith("---") && !l.startsWith("+++"));
  if (!shown.some((l) => l.startsWith("-") || l.startsWith("+")))
    return <p className="text-sm text-muted-foreground">The words are the same as the version before.</p>;
  return (
    <ul className="overflow-hidden rounded-xl text-[13px] leading-relaxed ring-1 ring-border">
      {shown.map((l, i) => {
        const out = l.startsWith("-");
        const put = l.startsWith("+");
        if (l.startsWith("@@"))
          return i === 0 ? null : (
            <li
              // biome-ignore lint/suspicious/noArrayIndexKey: the lines of a saved comparison never move
              key={i}
              aria-hidden
              className="border-t border-border bg-muted px-3 py-0.5 text-center text-muted-foreground"
            >
              ⋯
            </li>
          );
        return (
          <li
            // biome-ignore lint/suspicious/noArrayIndexKey: the lines of a saved comparison never move
            key={i}
            className={cn(
              "flex gap-2 px-3 py-1 break-words whitespace-pre-wrap",
              out && "bg-destructive/10",
              put && "bg-success/10",
              !out && !put && "text-foreground/80",
            )}
          >
            <span className="w-16 shrink-0 text-xs font-medium text-foreground/80">
              {out ? "Taken out" : put ? "Put in" : ""}
            </span>
            <span className={cn("min-w-0 flex-1", out && "line-through decoration-[color:var(--destructive)]/50")}>
              {l.slice(1) || " "}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

function OneVersion({ bid, v, canAccept }: { bid: string; v: Version; canAccept: boolean }) {
  const [reading, setReading] = useState(false);
  const accept = useAction(() => api.post(bpath(bid, `/legal/versions/${v.id}/accept`)), {
    invalidate: legalPaths(bid),
    success: "This version is now the contract's text",
  });
  const worth = v.review.filter((r) => ["flagged", "removed"].includes(r.verdict)).length;
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold">Version {v.version}</span>
          <span className="text-sm text-foreground/80">{authorWord(v.author)}</span>
          <Pill word={versionWord(v.status)} />
          {v.created_at ? (
            <span className="text-[13px] text-muted-foreground">{formatDateTime(v.created_at)}</span>
          ) : null}
        </div>
        <div className="flex flex-wrap gap-2">
          {v.body ? (
            <Button size="sm" variant="ghost" aria-expanded={reading} onClick={() => setReading((r) => !r)}>
              {reading ? "Hide the full text" : "Read the full text"}
            </Button>
          ) : null}
          {v.status === "open" && canAccept ? (
            <Button
              size="sm"
              variant="primary"
              loading={accept.isPending}
              onClick={async () => {
                const yes = await ask({
                  title: `Use version ${v.version} as the contract?`,
                  body:
                    worth > 0
                      ? "Some of your standard wording was changed or taken out in this version. Its words replace the contract's text."
                      : "Its words replace the contract's text. Nothing is sent to anyone.",
                  confirmLabel: "Use this version",
                });
                if (yes) accept.mutate();
              }}
            >
              Use this version
            </Button>
          ) : null}
        </div>
      </div>
      {v.version > 1 ? (
        <div className="mt-3">
          <p className="mb-1.5 text-[13px] font-medium text-foreground/80">What changed</p>
          <Changes lines={v.diff} />
        </div>
      ) : (
        <p className="mt-2 text-sm text-muted-foreground">The draft as it was first written.</p>
      )}
      {v.review.length ? (
        <div className="mt-4">
          <p className="mb-1.5 text-[13px] font-medium text-foreground/80">Against your standard wording</p>
          <ul className="space-y-1.5">
            {v.review.map((r) => (
              <li key={r.clause} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-sm">
                <Pill word={verdictWord(r.verdict)} />
                <span className="font-medium">{r.title}</span>
                {verdictMeans(r.verdict) ? (
                  <span className="text-[13px] text-muted-foreground">{verdictMeans(r.verdict)}</span>
                ) : null}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-[13px] text-muted-foreground">
            This compares words, not meaning. A changed number or date can still read as kept, so always read what
            changed above.
          </p>
        </div>
      ) : null}
      {reading && v.body ? <Reading text={v.body} className="mt-3" /> : null}
    </li>
  );
}

export function Versions({ bid, c }: { bid: string; c: Contract }) {
  const [adding, setAdding] = useState(false);
  const versions = useApi<{ items: Version[] }>(bpath(bid, `/legal/contracts/${c.id}/versions`));
  const draft = c.status === "draft";
  const add = (
    <Button icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Add a version
    </Button>
  );
  return (
    <>
      <Section
        title="Changes"
        subtitle={
          draft
            ? "When the other side sends the text back changed, paste it here. You see what changed before you agree to it."
            : "Every version this contract went through before it was signed."
        }
        action={draft ? add : undefined}
        flush
      >
        <Loaded query={versions} rows={2}>
          {(d) =>
            d.items.length ? (
              <ul className="divide-y divide-border border-t border-border">
                {[...d.items].reverse().map((v) => (
                  <OneVersion key={v.id} bid={bid} v={v} canAccept={draft} />
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={<GitCompareArrows className="size-5" aria-hidden />}
                title="No changes yet"
                body={
                  draft
                    ? "The text above is the first draft. Add a version when you or the other side change it."
                    : "This contract was signed as it was first written."
                }
                action={draft ? add : undefined}
              />
            )
          }
        </Loaded>
      </Section>
      {draft ? <AddVersion bid={bid} c={c} open={adding} onClose={() => setAdding(false)} /> : null}
    </>
  );
}

/* ------------------------------------------------------------------ add a version */

function AddVersion({ bid, c, open, onClose }: { bid: string; c: Contract; open: boolean; onClose: () => void }) {
  const [author, setAuthor] = useState<"them" | "us">("them");
  const [body, setBody] = useState(c.body);
  const [preview, setPreview] = useState<string | null>(null);
  const clauses = useApi<{ items: Clause[] }>(open ? bpath(bid, "/legal/clauses") : null);
  // Start from the text as it stands each time the form opens.
  useEffect(() => {
    if (open) {
      setBody(c.body);
      setPreview(null);
    }
  }, [open, c.body]);
  const expand = useAction(() => api.post<{ text: string }>(bpath(bid, "/legal/clauses/expand"), { text: body }), {
    onSuccess: (r) => setPreview(r.text),
  });
  const save = useAction(() => api.post<Version>(bpath(bid, `/legal/contracts/${c.id}/versions`), { body, author }), {
    invalidate: legalPaths(bid),
    success: "Version saved. The contract's text has not changed yet.",
    onSuccess: onClose,
  });
  const tagged = body.includes("{{clause:");
  const same = body.trim() === c.body.trim();
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add a version"
      subtitle="The contract's text stays as it is until you choose to use a version."
      submit="Save this version"
      pending={save.isPending}
      disabled={!body.trim() || same}
      onSubmit={() => save.mutate()}
    >
      <div>
        <p className="mb-1.5 text-[13px] font-medium text-foreground/80">Who wrote this version</p>
        <Segmented
          value={author}
          onChange={setAuthor}
          options={[
            { value: "them", label: "The other side" },
            { value: "us", label: "You" },
          ]}
        />
      </div>
      <Field
        label="The full text of this version"
        hint={
          same
            ? "This is the text as it stands. Change it, or paste the other side's text over it."
            : "The whole contract, not only the part that changed."
        }
      >
        {(id) => (
          <Textarea
            id={id}
            required
            maxLength={200000}
            className="min-h-64"
            value={body}
            onChange={(e) => {
              setBody(e.target.value);
              setPreview(null);
            }}
          />
        )}
      </Field>
      <div className="rounded-xl bg-muted px-4 py-3 text-[13px] text-foreground/80">
        {clauses.data?.items.length ? (
          <>
            <p>To drop in your standard wording, type its short name where it belongs:</p>
            <ul className="mt-1.5 space-y-0.5">
              {clauses.data.items.map((cl) => (
                <li key={cl.key}>
                  <code className="font-mono text-xs text-foreground">{`{{clause:${cl.key}}}`}</code> {cl.title}
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p>
            You have no standard wording yet. Write your usual terms once under{" "}
            <Go to={hubPath(bid)} search={{ tab: "clauses" }}>
              Standard wording
            </Go>{" "}
            and every version is checked against them.
          </p>
        )}
        {tagged ? (
          <div className="mt-2">
            <Button size="sm" loading={expand.isPending} onClick={() => expand.mutate()}>
              Show the text with the wording filled in
            </Button>
          </div>
        ) : null}
      </div>
      {preview !== null ? (
        <div>
          <p className="mb-1.5 text-[13px] font-medium text-foreground/80">How it will read</p>
          <Reading text={preview} />
        </div>
      ) : null}
    </FormSheet>
  );
}
