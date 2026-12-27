/** The business's own mailbox, and the mail it brought in. */
import { Mail as MailIcon, Paperclip, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { DataTable, Loaded, LoadedList, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, Input } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { ApiError, api, errorMessage } from "@/lib/api";
import { sentence, timeAgo } from "@/lib/format";
import { useAction, useApi, useList } from "@/lib/queries";
import { ConnectForm, SignInButtons } from "./connect-form";
import { Chips, dayTime, MailKind, mailPath, Notice, paths, Row, Rows, useGo, useZone } from "./parts";
import { useTyped } from "./typed";
import type { Mail, Mailbox, Mailboxes } from "./types";

/** What the sign-in page of Google or Microsoft sent the person back with. */
const CAME_BACK: Record<string, string> = {
  denied: "The sign-in was cancelled, so nothing was connected.",
  expired: "That took too long, so nothing was connected. Try again.",
  permission_missing: "Reading and sending both need to be allowed. Try again and leave both boxes ticked.",
};

export function MailTab({ bid }: { bid: string }) {
  const p = paths(bid);
  const [connected, setConnected] = useParam("connected");
  const [failed, setFailed] = useParam("error");
  const [checking, setChecking] = useState(false);
  const [form, setForm] = useState<{ address?: string } | null>(null);
  const boxes = useApi<Mailboxes>(p.mailboxes, { refetchInterval: checking ? 2500 : 60_000 });
  // Reading happens in the background: look more often until the mailbox says it was read, for a short while.
  const read = boxes.data?.items.map((b) => b.last_synced_at).join();
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new reading ends the wait
  useEffect(() => setChecking(false), [read]);
  useEffect(() => {
    if (!checking) return;
    const stop = setTimeout(() => setChecking(false), 20_000);
    return () => clearTimeout(stop);
  }, [checking]);
  return (
    <>
      {connected ? (
        <Notice tone="good" className="mb-4 flex flex-wrap items-center justify-between gap-2">
          Mailbox connected. The first mail shows here in a minute or two.
          <Button size="sm" variant="ghost" onClick={() => setConnected(null)}>
            Close
          </Button>
        </Notice>
      ) : null}
      {failed ? (
        <Notice tone="warning" className="mb-4 flex flex-wrap items-center justify-between gap-2">
          {CAME_BACK[failed] ?? "The mailbox couldn't be connected. Try again."}
          <Button size="sm" variant="ghost" onClick={() => setFailed(null)}>
            Close
          </Button>
        </Notice>
      ) : null}
      <Loaded query={boxes}>
        {({ items, sign_in }) => {
          const signIn = { google: !!sign_in?.google, microsoft: !!sign_in?.microsoft };
          return (
            <>
              <Section
                flush
                title="Your mailbox"
                subtitle="The address your customers write to. Replies go out from it, and the assistant can find things in it."
                action={items.length ? <Button onClick={() => setForm({})}>Connect another</Button> : undefined}
              >
                {items.length ? (
                  <Rows label="Connected mailboxes">
                    {items.map((b) => (
                      <BoxRow
                        key={b.id}
                        bid={bid}
                        box={b}
                        signIn={signIn}
                        checking={checking}
                        onCheck={() => setChecking(true)}
                        onReconnect={() => setForm({ address: b.address })}
                      />
                    ))}
                  </Rows>
                ) : (
                  <EmptyState
                    icon={<MailIcon className="size-6" />}
                    title="No mailbox connected"
                    body="Connect the address your customers write to. The assistant reads what comes in, finds things for you, and replies go out from your own address. Only the owner can connect it."
                    action={
                      <div className="flex flex-wrap justify-center gap-2">
                        <SignInButtons bid={bid} signIn={signIn} />
                        <Button
                          variant={signIn.google || signIn.microsoft ? "secondary" : "primary"}
                          onClick={() => setForm({})}
                        >
                          Connect with a password
                        </Button>
                      </div>
                    }
                  />
                )}
              </Section>
              {items.length ? <MailList bid={bid} read={items.map((b) => b.last_synced_at).join()} /> : null}
              {form ? (
                <ConnectForm
                  bid={bid}
                  address={form.address}
                  signIn={signIn}
                  onClose={() => setForm(null)}
                  onDone={() => {
                    setForm(null);
                    setChecking(true);
                  }}
                />
              ) : null}
            </>
          );
        }}
      </Loaded>
    </>
  );
}

const HOW: Record<string, string> = {
  imap: "Connected with a password",
  google: "Signed in with Google",
  microsoft: "Signed in with Microsoft",
};

function BoxRow({
  bid,
  box,
  signIn,
  checking,
  onCheck,
  onReconnect,
}: {
  bid: string;
  box: Mailbox;
  signIn: Mailboxes["sign_in"];
  checking: boolean;
  onCheck: () => void;
  onReconnect: () => void;
}) {
  const p = paths(bid);
  const sync = useAction(() => api.post(`${p.mailboxes}/${box.id}/sync`), {
    invalidate: [p.mailboxes],
    success: "Checking for new mail",
    onSuccess: onCheck,
  });
  const remove = useAction(() => api.delete(`${p.mailboxes}/${box.id}`), {
    invalidate: [p.mailboxes, p.mail],
    success: "Mailbox disconnected",
  });
  const askRemove = async () => {
    const sure = await ask({
      title: `Disconnect ${box.address}?`,
      body: "Its password and the copies of its mail kept here are deleted. Nothing changes in the mailbox itself.",
      confirmLabel: "Disconnect",
      destructive: true,
    });
    if (sure) remove.mutate();
  };
  const lost = box.status === "error";
  const badge = lost ? (
    <Badge tone="critical">Needs reconnecting</Badge>
  ) : box.status === "connected" ? (
    <Badge tone="good">Reading mail</Badge>
  ) : (
    <Badge>{sentence(box.status)}</Badge>
  );
  const checked = box.last_synced_at ? `Last checked ${timeAgo(box.last_synced_at)}` : "Not read yet";
  return (
    <Row
      title={
        <span className="flex flex-wrap items-center gap-2">
          <span className="min-w-0 break-all">{box.address}</span> {badge}
        </span>
      }
      detail={
        <>
          {HOW[box.provider] ?? sentence(box.provider)} · {checked}
          {lost ? (
            <span className="mt-1 block text-foreground/80">
              {box.last_error ? `${box.last_error.replace(/\.$/, "")}. ` : ""}New mail isn't read and replies go out
              from the platform's address until you connect it again.
            </span>
          ) : null}
        </>
      }
    >
      {lost ? (
        box.provider === "imap" ? (
          <Button size="sm" variant="primary" onClick={onReconnect}>
            Connect again
          </Button>
        ) : (
          <SignInButtons bid={bid} signIn={signIn} only={box.provider} />
        )
      ) : (
        <Button size="sm" loading={sync.isPending || checking} onClick={() => sync.mutate()}>
          Check for new mail
        </Button>
      )}
      <Button size="sm" variant="ghost" loading={remove.isPending} onClick={askRemove}>
        Disconnect
      </Button>
    </Row>
  );
}

const SHOW = [
  { value: "", label: "All" },
  { value: "person", label: "From people" },
  { value: "sent", label: "Sent" },
  { value: "automated", label: "Automatic" },
  { value: "bounce", label: "Didn't arrive" },
];

function MailList({ bid, read }: { bid: string; read: string }) {
  const zone = useZone(bid);
  const go = useGo();
  const [kind, setKind] = useState("");
  const [typed, setTyped, q] = useTyped();
  const query = new URLSearchParams({ limit: "50" });
  if (kind) query.set("kind", kind);
  if (q) query.set("q", q);
  const mail = useList<Mail>(`${paths(bid).mail}?${query}`);
  const { refetch } = mail;
  // The mailbox was read again: the list may have grown.
  // biome-ignore lint/correctness/useExhaustiveDependencies: only when the mailbox was read, not on every render
  useEffect(() => {
    void refetch();
  }, [read]);
  const barred = mail.error instanceof ApiError && mail.error.status === 403;
  return (
    <Section
      flush
      title="Mail"
      subtitle="What came in and what went out. Newsletters and receipts are kept for 90 days."
    >
      <div className="space-y-2 px-5 pb-3">
        <div className="relative max-w-md">
          <Search className="pointer-events-none absolute top-3 start-3 size-4 text-muted-foreground" aria-hidden />
          <Input
            type="search"
            aria-label="Search mail"
            placeholder="Search by sender, subject or words"
            className="ps-9"
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
          />
        </div>
        <Chips label="Show" value={kind} onChange={setKind} options={SHOW} />
      </div>
      {barred ? (
        <EmptyState title="Mail is for editors" body={errorMessage(mail.error)} />
      ) : (
        <LoadedList list={mail}>
          {(rows) => (
            <>
              <DataTable
                label="Mail"
                rows={rows}
                rowKey={(m) => m.id}
                onRowClick={(m) => go(mailPath(bid, m.id))}
                hasMore={mail.hasMore}
                onMore={mail.more}
                loadingMore={mail.loadingMore}
                empty={
                  q || kind ? (
                    <EmptyState title="Nothing matches" body="Try other words, or show all mail." />
                  ) : (
                    <EmptyState title="No mail yet" body="New mail is looked for every few minutes." />
                  )
                }
                columns={[
                  { header: "Who", className: "max-w-52", cell: (m) => <span className="break-words">{who(m)}</span> },
                  {
                    header: "Subject",
                    className: "w-full",
                    cell: (m) => (
                      <span className="block min-w-0">
                        <span className="font-medium break-words">{m.subject || "No subject"}</span>
                        {m.attachments?.length ? (
                          <span className="ms-2 inline-flex items-center gap-0.5 text-muted-foreground">
                            <Paperclip className="size-3.5" aria-label="Attachments" />
                            {m.attachments.length}
                          </span>
                        ) : null}
                        <span className="line-clamp-1 text-[13px] break-all text-muted-foreground">{m.snippet}</span>
                      </span>
                    ),
                  },
                  { header: "Kind", cell: (m) => <MailKind kind={m.kind} /> },
                  { header: "When", className: "whitespace-nowrap", cell: (m) => dayTime(m.received_at, zone) },
                ]}
              />
              {mail.first?.more_matches ? (
                <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground">
                  These are the best matches. Add a word to narrow it down.
                </p>
              ) : null}
            </>
          )}
        </LoadedList>
      )}
    </Section>
  );
}

function who(m: Mail): string {
  const others = m.to?.length > 1 ? ` and ${m.to.length - 1} more` : "";
  if (m.kind === "bounce") return `Not delivered to ${m.to?.[0] ?? "someone"}${others}`;
  if (m.direction === "out") return `To ${m.to?.[0] ?? "someone"}${others}`;
  return m.from?.name || m.from?.address || "Unknown sender";
}
