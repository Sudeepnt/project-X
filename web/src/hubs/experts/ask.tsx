/** Asking a licensed person: who, how much of it they take on, and what they need to know. */
import { useState } from "react";
import { FormSheet } from "@/components/kit";
import { Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { badLink, DocsInput, filled, ownRecord, useGo } from "./parts";
import type { Doc, ExpertRequest, ExpertSettings, Pack, PendingDecision } from "./types";
import { HOW, kindWord, lines } from "./words";

export function AskSheet({ bid, decision, onClose }: { bid: string; decision?: string; onClose: () => void }) {
  const go = useGo();
  const settings = useApi<ExpertSettings>(bpath(bid, "/desk/settings")).data;
  const waiting = useApi<{ items: PendingDecision[] }>(bpath(bid, "/decisions?status=pending&kind=approval&limit=100"));
  const [kind, setKind] = useState("accounting");
  const [tier, setTier] = useState(1);
  const [pack, setPack] = useState("");
  const [title, setTitle] = useState("");
  const [facts, setFacts] = useState("");
  const [questions, setQuestions] = useState("");
  const [draft, setDraft] = useState("");
  const [docs, setDocs] = useState<Doc[]>([]);
  const [about, setAbout] = useState(decision ?? "");
  const [agreed, setAgreed] = useState(false);
  const packs = useApi<{ items: Pack[] }>(tier === 2 ? bpath(bid, "/packs") : null).data?.items;
  const modules = settings?.kind_modules?.[kind] ?? [];
  // Each kind of expert looks after some departments; offer the work of those.
  const own = (packs ?? []).filter((p) => modules.includes(p.module));
  const chosen = own.find((p) => p.key === pack)?.key ?? own[0]?.key ?? "";
  const how = HOW.find((h) => h.tier === tier);
  const fee = how && settings ? settings.platform_fee_usd_cents[how.fee] : 0;
  // The server names this fee in US dollars, whatever the business's own currency is.
  const feeText = fee > 0 ? formatMoney(fee, "USD") : null;
  const send = useAction(
    () =>
      api.post<ExpertRequest>(bpath(bid, "/desk/requests"), {
        tier,
        kind,
        title: title.trim(),
        facts: facts.trim(),
        questions: lines(questions).slice(0, 20),
        draft: draft.trim(),
        documents: filled(docs),
        decision_id: about || undefined,
        pack: tier === 2 ? chosen : undefined,
        confirm_fee_usd: feeText ? fee / 100 : undefined,
      }),
    {
      invalidate: [bpath(bid, "/desk")],
      success: (r) =>
        r.professional
          ? `Sent to ${r.professional}, who looks after this for you.`
          : "Sent. You'll hear when someone takes it.",
      onSuccess: (r) => {
        onClose();
        go(ownRecord(bid, r.id));
      },
    },
  );
  const linkError = badLink(docs);
  const ready = title.trim().length >= 3 && !linkError && (tier !== 2 || !!chosen) && (!feeText || agreed);
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Ask an expert"
      subtitle="A licensed person takes it and tells you their price first, if they charge one. You pay them directly."
      submit="Send it"
      pending={send.isPending}
      disabled={!ready}
      onSubmit={() => send.mutate()}
    >
      <Field label="Who do you need?">
        {(id) => (
          <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
            {(settings?.kinds ?? ["accounting"]).map((k) => (
              <option key={k} value={k}>
                {kindWord(k)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <fieldset>
        <legend className="mb-1.5 text-[13px] font-medium text-text-2">How much should they do?</legend>
        <div className="space-y-2">
          {HOW.map((h) => (
            <label
              key={h.tier}
              className={cn(
                "flex cursor-pointer items-start gap-3 rounded-[12px] p-3 ring-1 focus-within:ring-2 focus-within:ring-accent",
                tier === h.tier ? "bg-accent-soft ring-accent" : "ring-hairline hover:bg-fill-2",
              )}
            >
              <input
                type="radio"
                name="how"
                className="mt-1"
                checked={tier === h.tier}
                onChange={() => {
                  setTier(h.tier);
                  setAgreed(false);
                }}
              />
              <span>
                <span className="block text-[14.5px] font-medium">{h.label}</span>
                <span className="block text-[13px] text-text-2">{h.say}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      {tier === 2 ? (
        <Field
          label="What should they look after?"
          hint={
            packs && !own.length ? "There is nothing of this kind to look after yet. Pick another expert." : undefined
          }
        >
          {(id) => (
            <Select id={id} value={chosen} disabled={!own.length} onChange={(e) => setPack(e.target.value)}>
              {own.map((p) => (
                <option key={p.key} value={p.key}>
                  {p.title}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ) : null}
      <Field label="What do you need?" hint="One line, such as “Check our quarterly return before we file”.">
        {(id) => (
          <Input id={id} minLength={3} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
        )}
      </Field>
      <Field label="What they should know">
        {(id) => <Textarea id={id} maxLength={20_000} value={facts} onChange={(e) => setFacts(e.target.value)} />}
      </Field>
      <Field label="Your questions" hint="One on each line.">
        {(id) => (
          <Textarea id={id} className="min-h-16" value={questions} onChange={(e) => setQuestions(e.target.value)} />
        )}
      </Field>
      <Field label="Something for them to check" hint="Paste the text. They can correct it and sign the result.">
        {(id) => (
          <Textarea
            id={id}
            className="min-h-16"
            maxLength={50_000}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
        )}
      </Field>
      <DocsInput value={docs} onChange={setDocs} />
      {linkError ? (
        <p className="text-[13px] text-critical" role="alert">
          A link starts with http:// or https://.
        </p>
      ) : null}
      {waiting.data?.items.length || about ? (
        <Field label="Is it about something waiting for your yes?" hint="They then see what is being decided.">
          {(id) => (
            <Select id={id} value={about} onChange={(e) => setAbout(e.target.value)}>
              <option value="">No</option>
              {about && !waiting.data?.items.some((d) => d.id === about) ? (
                <option value={about}>The decision you came from</option>
              ) : null}
              {waiting.data?.items.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ) : null}
      {feeText ? (
        <label className="flex items-start gap-2.5 rounded-[12px] bg-fill-2 p-3.5 text-[14px]">
          <input type="checkbox" className="mt-1" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
          <span>I agree to our fee of {feeText} for this. The expert's own price is separate and comes first.</span>
        </label>
      ) : null}
    </FormSheet>
  );
}
