/** One mistake: the facts, then why it happened and what changed, which closes it. */
import { useState } from "react";
import { Facts, Loaded, Section } from "@/components/kit";
import { Badge, Button, Field, PageHeader, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { contentPath, decisionPath, freedomPath, productPath } from "./links";
import { HandSwitch } from "./mistakes";
import type { Mistake } from "./types";
import { Back, departmentWord, Go, mistakeKindWord, mistakeTitle, Note, SeriousBadge, workWord } from "./words";

export function MistakePage({ bid, id }: { bid: string; id: string }) {
  const mistake = useApi<Mistake>(bpath(bid, `/incidents/${id}`));
  return (
    <div>
      <Back bid={bid} tab="mistakes">
        Mistakes
      </Back>
      <Loaded query={mistake}>{(m) => <MistakeView bid={bid} m={m} reload={() => mistake.refetch()} />}</Loaded>
    </div>
  );
}

function MistakeView({ bid, m, reload }: { bid: string; m: Mistake; reload: () => void }) {
  const open = m.status === "open";
  return (
    <>
      <PageHeader
        title={<span className="break-words">{mistakeTitle(m)}</span>}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={open ? "accent" : "good"}>{open ? "Open" : "Closed"}</Badge>
            <SeriousBadge value={m.severity} />
            {m.rescued ? <Badge tone="warning">Finished by hand</Badge> : null}
          </span>
        }
      />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="min-w-0">
          {open ? (
            <CloseForm bid={bid} m={m} reload={reload} />
          ) : (
            <>
              <Section title="Why it happened">
                <p className="whitespace-pre-wrap break-words text-[15px] leading-relaxed">{m.cause}</p>
              </Section>
              <Section title="What changed">
                <p className="whitespace-pre-wrap break-words text-[15px] leading-relaxed">{m.fix}</p>
              </Section>
              {m.post_id ? (
                <Note>
                  A draft post about this is waiting in Content. Nothing is posted without your yes.{" "}
                  <Go to={contentPath(bid)}>Open Content</Go>
                </Note>
              ) : null}
            </>
          )}
        </div>
        <div className="min-w-0">
          <Section title="About this">
            <Facts
              rows={[
                ["When", formatDateTime(m.occurred_at)],
                ["Part of the business", departmentWord(m.module)],
                ["How it got here", mistakeKindWord(m.kind)],
                ["Kind of work", m.action_type ? workWord(m.action_type) : null],
                ["Closed", m.closed_at ? formatDateTime(m.closed_at) : null],
                [
                  "See also",
                  m.source.type === "decision" ? (
                    <Go key="d" to={decisionPath(bid, m.source.id)}>
                      The decision behind it
                    </Go>
                  ) : m.source.type === "monitor_outage" ? (
                    <Go key="m" to={productPath(bid, "monitors")}>
                      Is it up?
                    </Go>
                  ) : null,
                ],
              ]}
            />
            {m.action_type ? (
              <Note className="mt-3">
                Because of this, the AI was given less freedom with this kind of work.{" "}
                <Go to={freedomPath(bid)}>See how far it may go</Go>
              </Note>
            ) : null}
          </Section>
        </div>
      </div>
    </>
  );
}

function CloseForm({ bid, m, reload }: { bid: string; m: Mistake; reload: () => void }) {
  const [cause, setCause] = useState("");
  const [fix, setFix] = useState("");
  const [rescued, setRescued] = useState(m.rescued);
  const close = useAction(
    () => api.post<Mistake>(bpath(bid, `/incidents/${m.id}/close`), { cause: cause.trim(), fix: fix.trim(), rescued }),
    {
      invalidate: [bpath(bid, "/incidents")],
      success: (r) => (r.post_id ? "Closed. A draft post was written from it." : "Closed"),
    },
  );
  return (
    <Section title="Close it" subtitle="Two short answers. It cannot be opened again once closed.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          close.mutate(undefined, {
            // Someone else closed it first: show what they wrote.
            onError: (error) => {
              if (error instanceof ApiError && error.status === 409) reload();
            },
          });
        }}
      >
        <Field label="Why did it happen?">
          {(id) => (
            <Textarea id={id} value={cause} maxLength={4000} required onChange={(e) => setCause(e.target.value)} />
          )}
        </Field>
        <Field label="What did you change so it does not happen again?">
          {(id) => <Textarea id={id} value={fix} maxLength={4000} required onChange={(e) => setFix(e.target.value)} />}
        </Field>
        <HandSwitch on={rescued} set={setRescued} />
        <div className="flex justify-end">
          <Button
            type="submit"
            variant="primary"
            loading={close.isPending}
            disabled={cause.trim().length < 3 || fix.trim().length < 3}
          >
            Close this mistake
          </Button>
        </div>
      </form>
    </Section>
  );
}
