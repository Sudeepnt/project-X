/** Businesses connected to yours, the meetings agreed between you, and who to keep in touch with. */
import { Copy, Link2, Plus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { DataTable, FormSheet, Loaded, Section } from "@/components/kit";
import { Button, EmptyState, Field, Input, Segmented, Select, Sheet, Switch } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatDateTime, formatDuration } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { KeepInTouch } from "./keep";
import { decisionPath, Go, Note, Pill } from "./parts";
import type { Connection, Meeting } from "./types";
import { meetingWord, type Word } from "./words";

const FREE_TIMES = "availability";
const connectionWord = (status: string): Word =>
  status === "active"
    ? ["Connected", "good"]
    : status === "revoked"
      ? ["Disconnected", "neutral"]
      : [status, "neutral"];

export function BusinessesTab({ bid }: { bid: string }) {
  const [connecting, setConnecting] = useState(false);
  const [meeting, setMeeting] = useState<Connection | null>(null);
  const links = useApi<{ items: Connection[] }>(bpath(bid, "/network/handshake/links"));
  const cut = useAction((id: string) => api.post(bpath(bid, `/network/handshake/links/${id}/revoke`)), {
    invalidate: [bpath(bid, "/network/handshake")],
    success: "Disconnected. They see nothing of yours any more.",
  });
  const connect = (
    <Button variant="primary" onClick={() => setConnecting(true)} icon={<Plus className="size-4" aria-hidden />}>
      Connect a business
    </Button>
  );
  return (
    <>
      <Section
        title="Connected to yours"
        subtitle="Your AI and theirs can find a time to meet. They only ever see when you are free, never what you are doing."
        flush
        action={links.data?.items.length ? connect : null}
      >
        <Loaded query={links} rows={2}>
          {({ items }) =>
            items.length ? (
              <ul className="divide-y divide-hairline border-t border-hairline">
                {items.map((l) => (
                  <li key={l.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3">
                    <div className="min-w-0 flex-1 basis-56">
                      <p className="flex flex-wrap items-center gap-2 text-[14.5px] font-medium">
                        {l.peer_name} <Pill word={connectionWord(l.status)} />
                      </p>
                      <p className="text-[13px] text-text-2">
                        {l.status !== "active"
                          ? "Connect again with a new code."
                          : l.granted.includes(FREE_TIMES)
                            ? "They can see when you are free."
                            : "They can't see when you are free, so only you can ask to meet."}
                      </p>
                    </div>
                    {l.status === "active" ? (
                      <div className="flex flex-wrap gap-2">
                        <Button size="sm" onClick={() => setMeeting(l)}>
                          Find a time to meet
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={cut.isPending}
                          onClick={async () => {
                            const sure = await ask({
                              title: `Disconnect ${l.peer_name}?`,
                              body: "It stops on both sides at once. Meetings already on your calendar stay there.",
                              confirmLabel: "Disconnect",
                              destructive: true,
                            });
                            if (sure) cut.mutate(l.id);
                          }}
                        >
                          Disconnect
                        </Button>
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={<Link2 className="size-6" />}
                title="No business is connected yet"
                body="Connect a supplier or a partner who also uses this, and your two AIs book meetings without the back and forth."
                action={connect}
              />
            )
          }
        </Loaded>
      </Section>
      <Meetings bid={bid} />
      <KeepInTouch bid={bid} />
      <Note>
        Looking for someone new to work with? Find them, and make a deal, in{" "}
        <Go to={areaPath(bid, "village", "find")}>the village</Go>.
      </Note>
      {connecting ? <ConnectSheet bid={bid} onClose={() => setConnecting(false)} /> : null}
      {meeting ? <MeetSheet bid={bid} link={meeting} onClose={() => setMeeting(null)} /> : null}
    </>
  );
}

function Meetings({ bid }: { bid: string }) {
  const list = useApi<{ items: Meeting[] }>(bpath(bid, "/network/handshake/meetings"));
  return (
    <Section
      title="Meetings with them"
      subtitle="The first time you are both free. Nothing is booked without a yes."
      flush
    >
      <Loaded query={list} rows={2}>
        {({ items }) => (
          <DataTable
            label="Meetings with connected businesses"
            rows={items}
            rowKey={(m) => m.ref}
            empty={<p className="border-t border-hairline px-5 py-4 text-[14px] text-muted">No meetings yet.</p>}
            columns={[
              {
                header: "Meeting",
                cell: (m) => (
                  <span className="block max-w-md">
                    <span className="block font-medium">{m.title}</span>
                    {m.with ? <span className="block text-[13px] text-muted">With {m.with}</span> : null}
                  </span>
                ),
              },
              { header: "When", cell: (m) => formatDateTime(m.starts_at) },
              { header: "Status", cell: (m) => <Pill word={meetingWord(m.status, m.role)} /> },
              {
                header: "",
                align: "right",
                cell: (m) =>
                  m.status === "proposed" && m.decision_id ? (
                    <Go to={decisionPath(bid, m.decision_id)}>Answer them</Go>
                  ) : m.status === "booked" ? (
                    <Go to={areaPath(bid, "calendar")}>See your calendar</Go>
                  ) : null,
              },
            ]}
          />
        )}
      </Loaded>
    </Section>
  );
}

function ConnectSheet({ bid, onClose }: { bid: string; onClose: () => void }) {
  const [way, setWay] = useState<"give" | "have">("give");
  const [share, setShare] = useState(true);
  const [code, setCode] = useState("");
  const [made, setMade] = useState<string | null>(null);
  const grant = share ? [FREE_TIMES] : [];
  const give = useAction(
    () => api.post<{ code: string }>(bpath(bid, "/network/handshake/invites"), { scopes: grant }),
    { onSuccess: (r) => setMade(r.code) },
  );
  const accept = useAction(
    () => api.post<Connection>(bpath(bid, "/network/handshake/accept"), { code: code.trim(), grant }),
    {
      invalidate: [bpath(bid, "/network/handshake")],
      success: (l) => `Connected to ${l.peer_name}`,
      onSuccess: onClose,
    },
  );
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(made ?? "");
      toast.success("Copied");
    } catch {
      toast.error("Your browser didn't let us copy. Select the code and copy it.");
    }
  };
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Connect a business"
      subtitle="One of you gives the other a code. Both of you must have an account here."
    >
      {made ? (
        <div className="space-y-4">
          <p className="text-[15px]">
            Give this code to the other business yourself. It works once, for 7 days, and we don't show it again.
          </p>
          <p className="rounded-[12px] bg-fill-2 p-3.5 font-mono text-[15px] break-all select-all" data-testid="code">
            {made}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" onClick={copy} icon={<Copy className="size-4" aria-hidden />}>
              Copy the code
            </Button>
            <Button onClick={onClose}>Done</Button>
          </div>
        </div>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (way === "give") give.mutate();
            else if (code.trim().length >= 10) accept.mutate();
          }}
        >
          <Segmented
            value={way}
            onChange={setWay}
            options={[
              { value: "give", label: "Give them a code" },
              { value: "have", label: "I have a code" },
            ]}
          />
          {way === "have" ? (
            <Field label="The code they gave you">
              {(id) => (
                <Input
                  id={id}
                  autoComplete="off"
                  maxLength={100}
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                />
              )}
            </Field>
          ) : null}
          <div className="flex items-center justify-between gap-4 rounded-[12px] bg-fill-2 p-3.5">
            <span>
              <span className="block text-[14.5px] font-medium">Let them see when you are free</span>
              <span className="block text-[13px] text-text-2">Free or busy, and nothing else.</span>
            </span>
            <Switch checked={share} onCheckedChange={setShare} label="Let them see when you are free" />
          </div>
          <Button
            type="submit"
            variant="primary"
            loading={give.isPending || accept.isPending}
            disabled={way === "have" && code.trim().length < 10}
          >
            {way === "give" ? "Make a code" : "Connect"}
          </Button>
        </form>
      )}
    </Sheet>
  );
}

interface Met {
  status: string;
  starts_at?: string;
  message?: string;
}

function MeetSheet({ bid, link, onClose }: { bid: string; link: Connection; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [minutes, setMinutes] = useState(30);
  const [days, setDays] = useState(7);
  const [none, setNone] = useState(false);
  const meet = useAction(
    () =>
      api.post<Met>(bpath(bid, `/network/handshake/links/${link.id}/meet`), {
        title: title.trim(),
        duration_minutes: minutes,
        within_days: days,
      }),
    {
      invalidate: [bpath(bid, "/network/handshake")],
      onSuccess: (r) => {
        if (r.status !== "proposed") {
          setNone(true);
          return;
        }
        toast.success(`${link.peer_name} was asked for ${formatDateTime(r.starts_at)}`);
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title={`Meet ${link.peer_name}`}
      subtitle="We look at both calendars and ask them for the first time you are both free."
      submit="Find a time and ask"
      pending={meet.isPending}
      disabled={!title.trim()}
      onSubmit={() => {
        setNone(false);
        meet.mutate();
      }}
    >
      <Field label="What is it about?" hint="They see this.">
        {(id) => <Input id={id} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="How long">
          {(id) => (
            <Select id={id} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
              {[15, 30, 45, 60, 90, 120].map((m) => (
                <option key={m} value={m}>
                  {formatDuration(m)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="How soon">
          {(id) => (
            <Select id={id} value={days} onChange={(e) => setDays(Number(e.target.value))}>
              <option value={3}>In the next 3 days</option>
              <option value={7}>In the next week</option>
              <option value={14}>In the next 2 weeks</option>
              <option value={21}>In the next 3 weeks</option>
            </Select>
          )}
        </Field>
      </div>
      {none ? (
        <p className="rounded-[12px] bg-[var(--warning-soft)] px-3.5 py-2.5 text-[14px]" role="status">
          You two have no free time in common then. Try a shorter meeting or look further ahead.
        </p>
      ) : null}
    </FormSheet>
  );
}
