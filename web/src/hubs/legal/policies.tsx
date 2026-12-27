/** Policies the public can read (privacy, terms, cookies), the outside tools named in them, and people's data requests. */
import { ExternalLink, FileText, Plug, Sparkles, UserRoundSearch } from "lucide-react";
import { useEffect, useState } from "react";
import { type Column, DataTable, FormSheet, Loaded, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Segmented, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime, sentence } from "@/lib/format";
import { bpath, gpath, useAction, useApi } from "@/lib/queries";
import { CopyButton, Go, legalPaths, Notice, Out, Pill, Reading } from "./parts";
import type { DataRequest, Policies, Policy } from "./types";
import { policyName, requestKind, requestWord } from "./words";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function PolicyCard({ p, onWrite }: { p: Policy; onWrite: () => void }) {
  const [reading, setReading] = useState(false);
  const live = p.version != null && p.body != null;
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-2 text-sm font-semibold">
            {policyName(p.kind)}
            {live ? <Badge tone="good">Public</Badge> : <Badge>Not published yet</Badge>}
          </p>
          {live ? (
            <p className="mt-0.5 text-[13px] text-muted-foreground">
              Version {p.version}
              {p.published_at ? `, published ${formatDateTime(p.published_at)}` : ""}
            </p>
          ) : (
            <p className="mt-0.5 text-[13px] text-muted-foreground">Nobody can read it until you publish it.</p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {live ? (
            <>
              <Button size="sm" variant="ghost" aria-expanded={reading} onClick={() => setReading((r) => !r)}>
                {reading ? "Hide the text" : "Read it"}
              </Button>
              <CopyButton text={p.url} label="Copy link" done="Link copied" />
            </>
          ) : null}
          <Button size="sm" variant={live ? "secondary" : "primary"} onClick={onWrite}>
            {live ? "Change it" : "Write it"}
          </Button>
        </div>
      </div>
      {live ? (
        <p className="mt-2 text-[13px]">
          <Out href={p.url} className="inline-flex items-center gap-1 font-medium text-link hover:underline">
            Open the public page
            <ExternalLink className="size-3.5" aria-hidden />
          </Out>
        </p>
      ) : null}
      {reading && p.body ? <Reading text={p.body} className="mt-3" /> : null}
    </li>
  );
}

function WritePolicy({
  bid,
  policy,
  contact,
  note,
  onClose,
}: {
  bid: string;
  policy: Policy | undefined;
  contact: string | null | undefined;
  note: string | undefined;
  onClose: () => void;
}) {
  const [body, setBody] = useState("");
  const [email, setEmail] = useState("");
  const kind = policy?.kind;
  // Only when another policy is opened: typing must not be thrown away by a refresh behind the form.
  // biome-ignore lint/correctness/useExhaustiveDependencies: see above
  useEffect(() => {
    if (kind) {
      setBody(policy?.body ?? "");
      setEmail(contact ?? "");
    }
  }, [kind]);
  const emailOk = EMAIL.test(email.trim());
  const draft = useAction(
    () =>
      api.post<{ body: string }>(bpath(bid, `/legal/policies/${kind}/draft`), {
        contact_email: email.trim(),
      }),
    { onSuccess: (r) => setBody(r.body) },
  );
  const publish = useAction(
    () =>
      api.post(bpath(bid, `/legal/policies/${kind}`), {
        body: body.trim(),
        ...(emailOk ? { contact_email: email.trim() } : {}),
      }),
    { invalidate: legalPaths(bid), success: "Published. It is public now.", onSuccess: onClose },
  );
  const name = kind ? policyName(kind) : "";
  return (
    <FormSheet
      open={!!policy}
      onClose={onClose}
      title={policy?.version != null ? `Change your ${name.toLowerCase()}` : `Write your ${name.toLowerCase()}`}
      subtitle="Nothing is public until you press Publish."
      submit="Publish"
      pending={publish.isPending}
      disabled={body.trim().length < 20}
      onSubmit={async () => {
        const yes = await ask({
          title: `Publish this ${name.toLowerCase()}?`,
          body: "It goes public straight away, for anyone with the link. You can publish a newer version at any time.",
          confirmLabel: "Publish",
        });
        if (yes) publish.mutate();
      }}
    >
      <div className="space-y-3 rounded-xl bg-muted p-4">
        <p className="text-sm font-medium">Start from a draft</p>
        <Field
          label="Where people can write to you about their data"
          hint="This address is printed in the draft."
          error={email.trim() && !emailOk ? "This doesn't look like an email address." : null}
        >
          {(id) => (
            <Input
              id={id}
              type="email"
              maxLength={200}
              placeholder="privacy@yourbusiness.example"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}
        </Field>
        <Button
          icon={<Sparkles className="size-4" aria-hidden />}
          loading={draft.isPending}
          disabled={!emailOk}
          onClick={async () => {
            if (
              body.trim() &&
              !(await ask({ title: "Replace the text below with a new draft?", confirmLabel: "Replace" }))
            )
              return;
            draft.mutate();
          }}
        >
          Write a draft for me
        </Button>
        {note ? <p className="text-[13px] text-foreground/80">{note}</p> : null}
      </div>
      <Field
        label="The text"
        hint="Read every line before you publish and change what is not true for your business. Check the names, the country and the contact address."
      >
        {(id) => (
          <Textarea
            id={id}
            required
            maxLength={100000}
            className="min-h-72"
            value={body}
            onChange={(e) => setBody(e.target.value)}
          />
        )}
      </Field>
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ people's data */

function DataRequests({ bid }: { bid: string }) {
  const list = useApi<DataRequest[]>(gpath(bid, "/compliance/requests"));
  const [kind, setKind] = useState<"export" | "erase">("export");
  const [email, setEmail] = useState("");
  const ok = EMAIL.test(email.trim());
  const send = useAction(
    () => api.post<DataRequest>(gpath(bid, "/compliance/requests"), { kind, email: email.trim() }),
    {
      invalidate: legalPaths(bid),
      success: (r) =>
        r.status === "not_found"
          ? "Nobody with that address is in your records"
          : r.kind === "erase"
            ? "Their details were erased"
            : "Their data is ready to download",
      onSuccess: () => setEmail(""),
    },
  );
  const go = async () => {
    if (kind === "erase") {
      const typed = await ask({
        title: "Erase this person's details for good?",
        body: `Everything you hold about ${email.trim()} is wiped at once. It cannot be undone.`,
        confirmLabel: "Erase for good",
        destructive: true,
        input: { label: "Type erase to confirm", required: true },
      });
      if (typed?.trim().toLowerCase() !== "erase") return;
    }
    send.mutate();
  };
  const columns: Column<DataRequest>[] = [
    { header: "Asked for", cell: (r) => <span className="font-medium">{requestKind(r.kind)}</span> },
    { header: "Status", cell: (r) => <Pill word={requestWord(r.status)} /> },
    { header: "When", cell: (r) => formatDateTime(r.requested_at) },
    {
      header: "Reference",
      cell: (r) => <span className="font-mono text-[13px]">{r.confirmation_code}</span>,
      wide: true,
    },
    {
      header: "Result",
      cell: (r) =>
        r.result?.download_url ? (
          <Out href={r.result.download_url}>Download their data</Out>
        ) : r.result?.erased ? (
          "Erased"
        ) : r.result?.note ? (
          <span className="text-foreground/80">{r.result.note}</span>
        ) : (
          "—"
        ),
    },
    { header: "Came from", wide: true, cell: (r) => (r.source === "cockpit" ? "Typed in here" : sentence(r.source)) },
  ];
  return (
    <Section
      title="Requests about personal data"
      subtitle="When someone asks to see what you hold about them, or to have it erased. Done at once; the list is your record that you answered."
      flush
    >
      <form
        className="flex flex-wrap items-end gap-3 px-5 pb-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (ok && !send.isPending) go();
        }}
      >
        <div>
          <p className="mb-1.5 text-[13px] font-medium text-foreground/80">They asked for</p>
          <Segmented
            value={kind}
            onChange={setKind}
            options={[
              { value: "export", label: "A copy of their data" },
              { value: "erase", label: "Erasing their data" },
            ]}
          />
        </div>
        <Field label="Their email address" className="min-w-0 flex-1 basis-56">
          {(id) => (
            <Input id={id} type="email" maxLength={320} value={email} onChange={(e) => setEmail(e.target.value)} />
          )}
        </Field>
        <Button type="submit" variant={kind === "erase" ? "danger" : "primary"} loading={send.isPending} disabled={!ok}>
          {kind === "erase" ? "Erase their data" : "Get their data"}
        </Button>
      </form>
      <Loaded query={list} rows={2}>
        {(rows) => (
          <DataTable
            label="Requests about personal data"
            rows={rows}
            columns={columns}
            rowKey={(r) => r.id}
            empty={
              <EmptyState
                icon={<UserRoundSearch className="size-5" aria-hidden />}
                title="No requests yet"
                body="When a customer asks for their data or asks you to delete it, enter their email address above."
              />
            }
          />
        )}
      </Loaded>
      <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground">
        How AI-made posts are labelled, and the privacy pages your social accounts link to, are in{" "}
        <Go to={`/b/${bid}/settings`} search={{ tab: "compliance" }}>
          Settings
        </Go>
        .
      </p>
    </Section>
  );
}

/* ------------------------------------------------------------------ the tab */

export function PoliciesTab({ bid }: { bid: string }) {
  const policies = useApi<Policies>(bpath(bid, "/legal/policies"));
  const tools = useApi<{ items: string[] }>(bpath(bid, "/legal/processors"));
  const [writing, setWriting] = useState<string | null>(null);
  return (
    <>
      <Section
        title="Your public policies"
        subtitle="What customers can read about how you handle their data and the terms you sell on. Only the owner can publish."
        flush
      >
        <Loaded query={policies} rows={3}>
          {(d) => (
            <>
              {d.note ? <Notice className="mx-5">{d.note}</Notice> : null}
              {d.items.length ? (
                <ul className="divide-y divide-border border-t border-border">
                  {d.items.map((p) => (
                    <PolicyCard key={p.kind} p={p} onWrite={() => setWriting(p.kind)} />
                  ))}
                </ul>
              ) : (
                <EmptyState icon={<FileText className="size-5" aria-hidden />} title="No policies to show" />
              )}
              <WritePolicy
                bid={bid}
                policy={d.items.find((p) => p.kind === writing)}
                contact={d.contact_email}
                note={d.note}
                onClose={() => setWriting(null)}
              />
            </>
          )}
        </Loaded>
      </Section>
      <Section
        title="Tools that handle your customers' data"
        subtitle="The outside tools you have connected. A privacy policy drafted here names them."
        flush
      >
        <Loaded query={tools} rows={1}>
          {(d) =>
            d.items.length ? (
              <ul className="flex flex-wrap gap-2 border-t border-border px-5 py-4">
                {d.items.map((t) => (
                  <li key={t}>
                    <Badge>{sentence(t)}</Badge>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={<Plug className="size-5" aria-hidden />}
                title="No outside tools connected yet"
                body="When you connect one, it is listed here and named in the next privacy policy you draft."
                action={<Go to={`/b/${bid}/tools`}>See the tools you can connect</Go>}
              />
            )
          }
        </Loaded>
      </Section>
      <DataRequests bid={bid} />
    </>
  );
}
