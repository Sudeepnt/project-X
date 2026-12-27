/** One skill to answer: what it may see, what it may ask to do, how it works, and our yes or no. */
import { ArrowLeft, Check, X } from "lucide-react";
import { Facts, Section } from "@/components/kit";
import { Badge, Button, Card, EmptyState, PageHeader } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatNumber, sentence } from "@/lib/format";
import { useAction } from "@/lib/queries";
import type { Waiting } from "./types";
import { countryName, departmentWord, expertWord, MARKET, mostWord, priceWord, whenWord } from "./words";

export function Review({ v, onBack }: { v: Waiting | undefined; onBack: () => void }) {
  const answer = useAction(
    (body: { approve: boolean; note: string }) =>
      api.post<{ status: string }>(`${MARKET}/versions/${v?.id}/review`, body),
    {
      invalidate: [MARKET],
      success: (r) =>
        r.status === "approved"
          ? "Approved. Businesses can add it now."
          : "Sent back. The partner can read your reason.",
      onSuccess: onBack,
    },
  );
  const back = (
    <Button
      variant="ghost"
      size="sm"
      className="mb-3"
      icon={<ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />}
      onClick={onBack}
    >
      All skills
    </Button>
  );
  if (!v)
    return (
      <div>
        {back}
        <Card>
          <EmptyState title="This one has been answered" body="Somebody already said yes or no to it." />
        </Card>
      </div>
    );
  const m = v.manifest;
  const approve = async () => {
    const sure = await ask({
      title: `Offer “${v.title}” to every business?`,
      body: v.live_version
        ? `Businesses that add it from now on get this version. The ${formatNumber(v.installs)} already using it stay on theirs.`
        : `${v.country ? `Businesses in ${countryName(v.country)}` : "Every business"} can find it and add it for ${priceWord(v).toLowerCase()}. It can only suggest the actions listed here, and the owner's own rules still decide.`,
      confirmLabel: "Approve it",
    });
    if (sure) answer.mutate({ approve: true, note: "" });
  };
  const refuse = async () => {
    const why = await ask({
      title: `Send “${v.title}” back?`,
      body: "The partner reads your reason, can change the skill and send it in again.",
      confirmLabel: "Send it back",
      input: {
        label: "What has to change",
        placeholder: "The step about refunds needs a person's yes",
        required: true,
      },
    });
    if (typeof why === "string" && why.trim()) answer.mutate({ approve: false, note: why.trim() });
  };
  const rules = m.compliance_rules ?? [];
  const money = v.may_do.some((d) => d.moves_money);
  return (
    <div>
      {back}
      <PageHeader
        title={v.title}
        subtitle={v.partner ? `By ${v.partner}` : undefined}
        actions={
          <>
            <Button icon={<X className="size-4" aria-hidden />} disabled={answer.isPending} onClick={refuse}>
              Send it back
            </Button>
            <Button
              variant="primary"
              icon={<Check className="size-4" aria-hidden />}
              loading={answer.isPending}
              onClick={approve}
            >
              Approve
            </Button>
          </>
        }
      />
      <Section title="What it is for">
        <p className="text-sm whitespace-pre-line">{v.description || "The partner wrote no description."}</p>
        <div className="mt-3">
          <Facts
            rows={[
              ["Department", departmentWord(v.module)],
              ["Country", v.country ? countryName(v.country) : "Any"],
              ["Price", priceWord(v)],
              ["Judged by", m.graded_by],
              ["Works with", m.tools?.join(", ")],
              ["Who can take over", m.handshake ? expertWord(m.handshake) : null],
              [
                "Version",
                v.live_version
                  ? `${v.version}. Version ${v.live_version} is on offer now, used by ${formatNumber(v.installs)}.`
                  : `${v.version}, never offered before`,
              ],
              [
                "The partner's own tests",
                m.tests?.length ? `${formatNumber(m.tests.length)}, all passed` : "None needed",
              ],
            ]}
          />
        </div>
      </Section>
      <div className="grid items-start gap-x-5 lg:grid-cols-2">
        <Section
          title="What it may see"
          subtitle="It is told when one of these happens, with these details and no others."
        >
          {v.may_see.length ? (
            <ul className="divide-y divide-border text-sm">
              {v.may_see.map((s) => (
                <li key={s.key} className="py-2.5">
                  <p className="font-medium">{s.what}</p>
                  <p className="text-[13px] text-muted-foreground">
                    {s.details.length ? s.details.map((d) => d.replace(/_/g, " ")).join(", ") : "No details"}
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">Nothing. It only adds dates to the calendar.</p>
          )}
        </Section>
        <Section
          title="What it may ask to do"
          subtitle="The business's own rules decide each time."
          action={money ? <Badge tone="warning">Moves money</Badge> : null}
        >
          {v.may_do.length ? (
            <ul className="divide-y divide-border text-sm">
              {v.may_do.map((d) => (
                <li key={d.key} className="py-2.5">
                  <p className="flex flex-wrap items-center gap-2 font-medium">
                    {d.title}
                    {d.moves_money ? <Badge tone="warning">Moves money</Badge> : null}
                    {d.can_be_undone ? null : <Badge tone="warning">Can't be taken back</Badge>}
                  </p>
                  {d.description ? <p className="text-[13px] text-foreground/80">{d.description}</p> : null}
                  <p className="text-[13px] text-muted-foreground">At most: {mostWord(d.most)}</p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">Nothing. It only adds dates to the calendar.</p>
          )}
        </Section>
      </div>
      {m.triggers?.length ? (
        <Section title="When it acts" subtitle="The exact words the owner will read. Words in brackets are filled in.">
          <ul className="divide-y divide-border text-sm">
            {m.triggers.map((t, i) => {
              const only = Object.entries(t.where ?? {}).map(([k, x]) => `${k.replace(/_/g, " ")} is “${x}”`);
              return (
                // biome-ignore lint/suspicious/noArrayIndexKey: read once, never reordered
                <li key={i} className="py-2.5">
                  <p className="text-[13px] text-muted-foreground">
                    {v.may_see.find((s) => s.key === t.event)?.what ?? sentence(t.event)}
                    {only.length ? `, only when ${only.join(" and ")}` : ""}
                  </p>
                  <p className="font-medium">
                    {t.propose.title.replace(/\{(\w+)\}/g, (_, f) => `[${f.replace(/_/g, " ")}]`)}
                  </p>
                  {t.propose.why_now ? <p className="text-[13px] text-foreground/80">{t.propose.why_now}</p> : null}
                </li>
              );
            })}
          </ul>
        </Section>
      ) : null}
      {rules.length ? (
        <Section title="Dates it puts in the calendar">
          <ul className="divide-y divide-border text-sm">
            {rules.map((r) => (
              <li key={r.key} className="py-2.5">
                <p className="font-medium">{r.title}</p>
                <p className="text-[13px] text-muted-foreground">
                  {whenWord(r)}
                  {r.authority ? `. It goes to: ${r.authority}` : ""}
                </p>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
      <Section title="Its steps">
        <ol className="list-decimal space-y-1.5 ps-5 text-sm">
          {m.playbook.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ol>
      </Section>
    </div>
  );
}
