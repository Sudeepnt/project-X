/** One case, for the professional who holds it: the file, their notes and corrections, and how it ends. */
import { ArrowLeft } from "lucide-react";
import { useEffect, useState } from "react";
import { Facts, FormSheet, Loaded, MoneyInput, Section } from "@/components/kit";
import { Button, EmptyState, Field, Input, PageHeader, Select, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime, formatMoney } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import type { Case } from "./types";
import { CaseBadge, howWord, Note, Written } from "./words";

const webAddress = (url: string | undefined) => (url && /^https?:\/\//i.test(url) ? url : null);

interface Props {
  business: string;
  request: string;
  onBack: () => void;
  onOpen: (key: string) => void;
}

export function CasePage({ business, request, onBack, onOpen }: Props) {
  const path = `/api/v1/desk/cases/${encodeURIComponent(business)}/${encodeURIComponent(request)}`;
  const one = useApi<Case>(path);
  return (
    <div>
      <Button
        variant="plain"
        className="-ms-3 mb-3"
        onClick={onBack}
        icon={<ArrowLeft className="size-4 rtl:rotate-180" />}
      >
        All cases
      </Button>
      {one.error && !one.data ? (
        <EmptyState
          title="This case isn't with you"
          body="It may have been withdrawn, or gone to someone else after the time to answer passed."
          action={<Button onClick={onBack}>See your cases</Button>}
        />
      ) : (
        <Loaded query={one}>
          {(c) => <CaseView c={c} path={path} openParent={(id) => onOpen(`${business}.${id}`)} />}
        </Loaded>
      )}
    </div>
  );
}

function CaseView({ c, path, openParent }: { c: Case; path: string; openParent: (id: string) => void }) {
  const [sheet, setSheet] = useState<"sign" | "return" | "propose" | null>(null);
  const end = useAction(() => api.post(`${path}/end`), {
    invalidate: ["/api/v1/desk"],
    success: "Ended. They have been told.",
  });
  const [unsaved, setUnsaved] = useState(false);
  const p = c.packet;
  const active = c.status === "accepted";
  const standing = c.tier === 2;
  const close = () => setSheet(null);
  return (
    <>
      <PageHeader
        title={c.title}
        subtitle={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <CaseBadge status={c.status} />
            <span>{howWord(c)}</span>
            {active && c.respond_by ? <span>Answer by {formatDateTime(c.respond_by)}</span> : null}
          </span>
        }
        actions={
          active ? (
            <>
              {c.may_propose.length ? <Button onClick={() => setSheet("propose")}>Put something forward</Button> : null}
              <Button onClick={() => setSheet("return")}>Hand it back</Button>
              {standing ? (
                <Button
                  variant="ghost"
                  loading={end.isPending}
                  onClick={async () => {
                    const sure = await ask({
                      title: "Stop looking after this?",
                      body: "Their new cases go to the open list again. What you signed stays signed.",
                      confirmLabel: "End it",
                      destructive: true,
                    });
                    if (sure) end.mutate();
                  }}
                >
                  End it
                </Button>
              ) : (
                <Button variant="primary" onClick={() => setSheet("sign")}>
                  Sign it off
                </Button>
              )}
            </>
          ) : c.status === "quoted" && standing ? (
            <Button
              variant="ghost"
              loading={end.isPending}
              onClick={async () => {
                const sure = await ask({
                  title: "Take your price back?",
                  body: "The request closes. They can ask again if they still need someone.",
                  confirmLabel: "Take it back",
                  destructive: true,
                });
                if (sure) end.mutate();
              }}
            >
              Take it back
            </Button>
          ) : null
        }
      />
      {c.status === "quoted" && c.quote ? (
        <Note className="mb-5">
          Your price of {formatMoney(c.quote.amount_minor, c.quote.currency ?? "USD")} is with them. You can read the
          case; the work starts when they accept.
        </Note>
      ) : null}
      {c.status === "returned" ? (
        <Note className="mb-5">You asked them: {c.returned_reason} It comes back to you when they answer.</Note>
      ) : null}
      <div className="grid items-start gap-5 lg:grid-cols-[1fr_300px]">
        <div>
          <Section title="The case">
            {p.action?.title ? (
              <div className="mb-4">
                <p className="text-[13px] font-medium text-text-2">What waits for your signature</p>
                <p className="mt-1 text-[15px]">
                  {p.action.amount_minor && p.action.currency
                    ? `${p.action.title}, ${formatMoney(p.action.amount_minor, p.action.currency)}`
                    : p.action.title}
                </p>
              </div>
            ) : null}
            {p.facts ? <Written label="What they told you">{p.facts}</Written> : null}
            {p.questions?.length ? (
              <div className="mb-4 last:mb-0">
                <p className="text-[13px] font-medium text-text-2">Their questions</p>
                <ul className="mt-1 list-disc space-y-1 ps-5 text-[15px]">
                  {p.questions.map((q) => (
                    <li key={q}>{q}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            {p.documents?.length ? (
              <div className="mb-4 last:mb-0">
                <p className="text-[13px] font-medium text-text-2">Papers</p>
                <ul className="mt-1 space-y-1 text-[15px]">
                  {p.documents.map((d) => {
                    const url = webAddress(d.url);
                    return (
                      <li key={`${d.name}${d.url}`} className="break-words">
                        {url ? (
                          <a
                            href={url}
                            target="_blank"
                            rel="noreferrer noopener"
                            className="font-medium text-accent underline-offset-4 hover:underline"
                          >
                            {d.name || url}
                          </a>
                        ) : (
                          d.name || "A paper"
                        )}
                        {d.note ? <span className="text-[13px] text-muted"> ({d.note})</span> : null}
                      </li>
                    );
                  })}
                </ul>
              </div>
            ) : null}
            {p.answers?.map((a) => (
              <div key={a.at} className="mb-4 last:mb-0">
                <p className="text-[13px] font-medium text-text-2">You asked: {a.asked}</p>
                <p className="mt-1 text-[15px] break-words whitespace-pre-wrap">{a.text}</p>
              </div>
            ))}
            {!active && p.draft && p.draft !== c.final ? <Written label="The text">{p.draft}</Written> : null}
            {p.original_draft && p.original_draft !== p.draft ? (
              <Written label="As they sent it">{p.original_draft}</Written>
            ) : null}
            {!p.facts && !p.questions?.length && !p.documents?.length && !p.action?.title && !p.draft ? (
              <p className="text-[14px] text-muted">They only gave a title. Hand it back to ask for more.</p>
            ) : null}
          </Section>
          {c.final ? (
            <Section title="What you signed">
              <p className="text-[15px] leading-relaxed break-words whitespace-pre-wrap">{c.final}</p>
            </Section>
          ) : null}
          {active ? <Work c={c} path={path} onUnsaved={setUnsaved} /> : null}
          <Section title="Your notes">
            {c.work_log.length ? (
              <ol className="space-y-3">
                {[...c.work_log].reverse().map((w) => (
                  <li key={`${w.at}${w.note ?? ""}`} className="border-s-2 border-hairline ps-3.5">
                    <p className="text-[15px] break-words whitespace-pre-wrap">
                      {w.note || (w.signed ? "Signed it." : w.edited_draft ? "Corrected the text." : "Worked on it.")}
                    </p>
                    <p className="mt-0.5 text-[13px] text-muted">
                      {formatDateTime(w.at)}
                      {w.note && w.edited_draft ? ", corrected the text" : null}
                      {w.note && w.signed ? ", signed" : null}
                    </p>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-[14px] text-muted">Nothing noted yet. The business sees each note you save.</p>
            )}
          </Section>
        </div>
        <Section title="The facts">
          <Facts
            rows={[
              ["Asked", c.created_at ? formatDateTime(c.created_at) : null],
              ["Started", c.accepted_at ? formatDateTime(c.accepted_at) : null],
              ["Your price", c.quote ? formatMoney(c.quote.amount_minor, c.quote.currency ?? "USD") : null],
              ["Signed", c.signed_off_at ? formatDateTime(c.signed_off_at) : null],
              ["Under licence", c.signer_licence],
              ["Carried out", c.proof?.executed_at ? formatDateTime(c.proof.executed_at) : null],
              [
                "Part of",
                c.parent_id ? (
                  <Button key="p" variant="plain" onClick={() => openParent(c.parent_id as string)}>
                    What you look after
                  </Button>
                ) : null,
              ],
            ]}
          />
        </Section>
      </div>
      {sheet === "sign" ? <SignSheet c={c} path={path} unsaved={unsaved} onClose={close} /> : null}
      {sheet === "return" ? <ReturnSheet path={path} onClose={close} /> : null}
      {sheet === "propose" ? <ProposeSheet c={c} path={path} onClose={close} /> : null}
    </>
  );
}

/* ------------------------------------------------------------------ doing the work */

function Work({ c, path, onUnsaved }: { c: Case; path: string; onUnsaved: (yes: boolean) => void }) {
  // Looking after something every month is not signed itself; the cases that come out of it are.
  const signs = c.tier !== 2 || !!c.packet.draft;
  const saved = c.packet.draft ?? "";
  const [draft, setDraft] = useState(saved);
  const [note, setNote] = useState("");
  useEffect(() => setDraft(saved), [saved]);
  const changed = draft !== saved;
  useEffect(() => onUnsaved(changed), [changed, onUnsaved]);
  const save = useAction(() => api.post(`${path}/work`, { note: note.trim(), draft: changed ? draft : undefined }), {
    invalidate: ["/api/v1/desk/cases"],
    success: "Saved. They can see it.",
    onSuccess: () => setNote(""),
  });
  return (
    <Section
      title="Your work"
      subtitle={signs ? "Correct the text, and note what you did or found." : "Note what you did or found this month."}
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (changed || note.trim()) save.mutate();
        }}
      >
        {signs ? (
          <Field label="The text you will sign" hint="What they sent stays as it was, beside yours.">
            {(id) => (
              <Textarea
                id={id}
                className="min-h-40"
                maxLength={50_000}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
              />
            )}
          </Field>
        ) : null}
        <Field label="A note">
          {(id) => (
            <Textarea
              id={id}
              className="min-h-16"
              maxLength={4000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          )}
        </Field>
        <Button type="submit" loading={save.isPending} disabled={!changed && !note.trim()}>
          Save your work
        </Button>
        {changed ? <p className="text-[13px] text-warning">You have changes that are not saved yet.</p> : null}
      </form>
    </Section>
  );
}

function SignSheet({ c, path, unsaved, onClose }: { c: Case; path: string; unsaved: boolean; onClose: () => void }) {
  const [note, setNote] = useState("");
  const [sure, setSure] = useState(false);
  const sign = useAction(() => api.post(`${path}/sign-off`, { note: note.trim(), confirm: sure }), {
    invalidate: ["/api/v1/desk"],
    success: "Signed. They have been told.",
    onSuccess: onClose,
  });
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Sign it off"
      subtitle="Your name and licence number go on it. This can't be taken back."
      submit="Sign it"
      pending={sign.isPending}
      disabled={!sure || unsaved || (!c.packet.draft && !note.trim())}
      onSubmit={() => sign.mutate()}
    >
      {unsaved ? (
        <p className="rounded-[12px] bg-[var(--warning-soft)] px-3.5 py-2.5 text-[14px]" role="alert">
          You changed the text and did not save it. Close this and save your work first, so you sign the right words.
        </p>
      ) : null}
      {c.packet.draft ? (
        <div className="max-h-60 overflow-y-auto rounded-[12px] bg-fill-2 p-3.5">
          <p className="text-[14px] break-words whitespace-pre-wrap">{c.packet.draft}</p>
        </div>
      ) : (
        <Note>There is no text on this case. Your note is your answer, so write it below.</Note>
      )}
      <Field label="A last note to them">
        {(id) => <Textarea id={id} maxLength={4000} value={note} onChange={(e) => setNote(e.target.value)} />}
      </Field>
      <label className="flex items-start gap-2.5 text-[14.5px]">
        <input type="checkbox" className="mt-1" checked={sure} onChange={(e) => setSure(e.target.checked)} />I have
        reviewed this and I sign it under my licence.
      </label>
    </FormSheet>
  );
}

function ReturnSheet({ path, onClose }: { path: string; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const send = useAction(() => api.post(`${path}/return`, { reason: reason.trim() }), {
    invalidate: ["/api/v1/desk"],
    success: "Handed back. It returns to you when they answer.",
    onSuccess: onClose,
  });
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Hand it back"
      subtitle="Say what is missing, or why you can't sign it as it stands."
      submit="Hand it back"
      pending={send.isPending}
      disabled={reason.trim().length < 3}
      onSubmit={() => send.mutate()}
    >
      <Field label="What do you need from them?">
        {(id) => <Textarea id={id} maxLength={4000} value={reason} onChange={(e) => setReason(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}

function ProposeSheet({ c, path, onClose }: { c: Case; path: string; onClose: () => void }) {
  const currency = c.currency ?? "USD";
  const [action, setAction] = useState(c.may_propose[0]?.action_type ?? "");
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [amount, setAmount] = useState<number | null>(null);
  const [blocked, setBlocked] = useState(false);
  const picked = c.may_propose.find((a) => a.action_type === action);
  const put = useAction(
    () =>
      api.post<{ status: string; decision_id: string | null }>(`${path}/propose`, {
        action_type: action,
        title: title.trim(),
        summary: summary.trim(),
        amount_minor: amount || undefined,
      }),
    {
      invalidate: ["/api/v1/desk/cases"],
      success: (r) => (r.decision_id ? "It's with them, signed by you." : ""),
      onSuccess: (r) => (r.decision_id ? onClose() : setBlocked(true)),
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Put something forward"
      subtitle="It reaches the business already signed by you. They still decide."
      submit="Send it to them"
      pending={put.isPending}
      disabled={!picked || title.trim().length < 3}
      onSubmit={() => {
        setBlocked(false);
        put.mutate();
      }}
    >
      <Field label="What should happen?" hint={picked?.description}>
        {(id) => (
          <Select id={id} value={action} onChange={(e) => setAction(e.target.value)}>
            {c.may_propose.map((a) => (
              <option key={a.action_type} value={a.action_type}>
                {a.title}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="In one line">
        {(id) => <Input id={id} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <Field label="Why, and what they should know">
        {(id) => <Textarea id={id} maxLength={10_000} value={summary} onChange={(e) => setSummary(e.target.value)} />}
      </Field>
      <Field label="Amount, if money is involved">
        {(id) => <MoneyInput id={id} currency={currency} value={amount} onChange={setAmount} />}
      </Field>
      {blocked ? (
        <p className="rounded-[12px] bg-[var(--warning-soft)] px-3.5 py-2.5 text-[14px]" role="status">
          This business's own rules don't let this through. Tell them in a note instead.
        </p>
      ) : null}
    </FormSheet>
  );
}
