/** One email, as plain text: what is in it comes from outside, so nothing in it can act. */
import { ArrowLeft, Paperclip } from "lucide-react";
import { Facts, Loaded, Section } from "@/components/kit";
import { EmptyState, PageHeader } from "@/components/ui";
import { ApiError, errorMessage } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { useApi } from "@/lib/queries";
import { areaPath, recordPath } from "../registry";
import { dayTime, Go, hubPath, MailKind, paths, useZone } from "./parts";
import type { Mail } from "./types";

const size = (bytes?: number) => {
  if (!bytes) return "";
  return bytes < 1_000_000
    ? `${formatNumber(Math.max(1, bytes / 1000))} KB`
    : `${formatNumber(Math.max(1, bytes / 1_000_000))} MB`;
};

/** Where the conversation this mail belongs to is answered. */
function belongsTo(bid: string, ref: NonNullable<Mail["ref"]>): { label: string; to: string } | null {
  const record = recordPath(bid, ref.type, ref.id);
  if (ref.type === "ticket") return { label: "Open the customer's question", to: record ?? areaPath(bid, "work") };
  if (ref.type === "inbox_item") return { label: "Open it in the inbox", to: record ?? areaPath(bid, "inbox") };
  return record ? { label: "Open what it belongs to", to: record } : null;
}

export function MailPage({ bid, id }: { bid: string; id: string }) {
  const zone = useZone(bid);
  const mail = useApi<Mail>(`${paths(bid).mail}/${id}`);
  const status = mail.error instanceof ApiError ? mail.error.status : 0;
  const back = (
    <Go to={hubPath(bid, "mail")} className="mb-3 inline-flex items-center gap-1.5 text-sm">
      <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden /> Mail
    </Go>
  );
  if (status === 404 || status === 403 || status === 422)
    return (
      <div>
        {back}
        {status === 403 ? (
          <EmptyState title="Mail is for editors" body={errorMessage(mail.error)} />
        ) : (
          <EmptyState
            title="This email is no longer here"
            body="The link may be old, or the mailbox it came from was disconnected."
          />
        )}
      </div>
    );
  return (
    <div className="mx-auto max-w-3xl">
      {back}
      <Loaded query={mail}>
        {(m) => {
          const from = m.from?.name ? `${m.from.name} (${m.from.address})` : m.from?.address;
          const place = m.ref ? belongsTo(bid, m.ref) : null;
          const person = m.contact_id ? recordPath(bid, "contact", m.contact_id) : null;
          const personLink = person ? <Go to={person}>Open their record</Go> : null;
          const answerLink = place ? <Go to={place.to}>{place.label}</Go> : null;
          return (
            <>
              <PageHeader title={m.subject || "No subject"} actions={<MailKind kind={m.kind} />} />
              <Section title="About this email">
                <Facts
                  rows={[
                    ["From", from],
                    [m.kind === "bounce" ? "Did not reach" : "To", m.to?.join(", ")],
                    ["When", dayTime(m.received_at, zone)],
                    ["The person", personLink],
                    ["To answer", answerLink],
                  ]}
                />
              </Section>
              <Section title="What it says">
                {m.text ? (
                  <p className="text-sm leading-relaxed break-words whitespace-pre-wrap">{m.text}</p>
                ) : (
                  <p className="text-sm text-muted-foreground">There is no text in this email.</p>
                )}
              </Section>
              {m.attachments?.length ? (
                <Section
                  title="Attachments"
                  subtitle="The files are not kept here. Open the email in your mailbox to get them."
                >
                  <ul className="space-y-2">
                    {m.attachments.map((a, i) => (
                      // biome-ignore lint/suspicious/noArrayIndexKey: two files may carry the same name; the list never reorders
                      <li key={`${i}-${a.name ?? ""}`} className="flex items-center gap-2 text-sm">
                        <Paperclip className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                        <span className="min-w-0 break-all">{a.name || "A file without a name"}</span>
                        <span className="shrink-0 text-muted-foreground">{size(a.size_bytes)}</span>
                      </li>
                    ))}
                  </ul>
                </Section>
              ) : null}
            </>
          );
        }}
      </Loaded>
    </div>
  );
}
