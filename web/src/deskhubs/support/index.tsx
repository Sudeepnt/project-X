/**
 * Support, for our own people. Two halves: what our clients ask us (their words, because they wrote them to us), and
 * how each client's own customers are being served (numbers only; a question's words open once somebody has taken it).
 */
import { CheckCircle2, MessagesSquare } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { DataTable, HubPage, Loaded, Stat, Stats, useParam } from "@/components/kit";
import { Badge, Card, EmptyState, Input, PageHeader, Segmented } from "@/components/ui";
import { KINDS } from "@/hubs/ask-us/types";
import { ApiError } from "@/lib/api";
import { formatNumber, formatWait, sentence, timeAgo } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { useApi } from "@/lib/queries";
import { CaseSheet } from "./case";
import { type Asked, DESK_SUPPORT, type Desk, type Served } from "./types";

export function Page() {
  const [name, setName] = useState("");
  const [show, setShow] = useState<"open" | "solved">("open");
  const [open, setOpen] = useParam("ask");
  const find = useDeferredValue(name.trim());
  const query = new URLSearchParams({ show });
  if (find) query.set("search", find);
  const q = useApi<Desk>(`${DESK_SUPPORT}?${query}`, { refetchInterval: 30_000, keep: true });
  if (q.error instanceof ApiError && q.error.status === 403)
    return (
      <div>
        <PageHeader title="Support" />
        <Card>
          <EmptyState
            title="This is for people on the desk"
            body="Once you look after a business, what it asks us shows here."
          />
        </Card>
      </div>
    );
  const t = q.data?.totals;
  const search =
    name || (q.data && (q.data.businesses > q.data.read || q.data.businesses > 8)) ? (
      <div className="flex min-w-56 flex-1 flex-wrap items-center gap-3 text-[13px] text-muted-foreground">
        <Input
          type="search"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Find a business by name"
          aria-label="Find a business by name"
          className="max-w-64"
        />
        {q.data && q.data.businesses > q.data.read
          ? `${formatNumber(q.data.read)} of ${formatNumber(q.data.businesses)} businesses are read here. Find the others by name.`
          : null}
      </div>
    ) : null;
  return (
    <>
      <HubPage
        title="Support"
        subtitle="What our clients ask us, and whose customers are waiting."
        tabs={[
          {
            id: "asks",
            label: "Clients asking us",
            count: show === "open" ? t?.to_answer : null,
            render: () => (
              <>
                <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-3">
                  <Segmented
                    size="sm"
                    value={show}
                    onChange={setShow}
                    options={[
                      { value: "open", label: "Not solved yet" },
                      { value: "solved", label: "Solved, last two weeks" },
                    ]}
                  />
                  {search}
                </div>
                <Card className="overflow-hidden">
                  <Loaded query={q}>
                    {(d) => (
                      <Asks
                        rows={d.asks}
                        show={show}
                        found={!!find}
                        onOpen={(a) => setOpen(`${a.business_id}.${a.id}`)}
                      />
                    )}
                  </Loaded>
                </Card>
              </>
            ),
          },
          {
            id: "customers",
            label: "Their customers",
            count: t?.customers_late,
            render: () => (
              <>
                {search ? <div className="mb-4 flex">{search}</div> : null}
                <Card className="overflow-hidden">
                  <Loaded query={q}>{(d) => <Customers rows={d.customers} />}</Loaded>
                </Card>
              </>
            ),
          },
        ]}
      >
        <Stats>
          <Stat
            label="Clients waiting for us"
            value={formatNumber(show === "open" ? t?.to_answer : null)}
            hint={
              t?.late && show === "open"
                ? `${formatNumber(t.late)} longer than ${q.data?.late_after_hours} hours`
                : undefined
            }
            tone={t?.late && show === "open" ? "critical" : undefined}
          />
          <Stat label="Customer questions with us" value={formatNumber(t?.with_us)} hint="Take them on your round" />
          <Stat label="Customers waiting for a client" value={formatNumber(t?.customers_waiting)} />
          <Stat
            label="Of those, late"
            value={formatNumber(t?.customers_late)}
            tone={t?.customers_late ? "warning" : undefined}
            hint={t?.customers_late ? "Past what the client promises" : undefined}
          />
        </Stats>
      </HubPage>
      <CaseSheet at={open} onClose={() => setOpen(null)} />
    </>
  );
}

const kindOf = (kind: string) => KINDS.find(([k]) => k === kind)?.[1] ?? sentence(kind);

function Asks({
  rows,
  show,
  found,
  onOpen,
}: {
  rows: Asked[];
  show: "open" | "solved";
  found: boolean;
  onOpen: (a: Asked) => void;
}) {
  return (
    <DataTable
      label="What clients asked us"
      rows={rows}
      rowKey={(a) => a.id}
      onRowClick={onOpen}
      empty={
        <EmptyState
          icon={<MessagesSquare className="size-6" />}
          title={found ? "Nothing from that business" : show === "open" ? "Nobody is waiting" : "Nothing solved lately"}
          body={
            show === "open"
              ? "When a client writes to us, it shows here, longest wait first."
              : "What we solved in the last two weeks shows here."
          }
        />
      }
      columns={[
        {
          header: "Question",
          cell: (a) => (
            <span className="block max-w-xl min-w-0">
              <span className="block font-medium">{a.subject}</span>
              <span className="block truncate text-[13px] text-muted-foreground">{a.business}</span>
            </span>
          ),
        },
        { header: "About", cell: (a) => kindOf(a.kind) },
        {
          header: "Who has it",
          wide: true,
          cell: (a) => (a.mine ? "You" : a.taken ? "Someone else" : "Nobody yet"),
        },
        {
          header: "Now",
          align: "right",
          className: "whitespace-nowrap",
          cell: (a) =>
            a.status === "open" && a.waiting_minutes != null ? (
              <Badge tone={a.late ? "critical" : "warning"}>Waits {formatWait(a.waiting_minutes)}</Badge>
            ) : a.status === "solved" ? (
              <span>{a.rating ? `${a.rating} of 5` : `Solved ${timeAgo(a.solved_at)}`}</span>
            ) : (
              <span className="text-muted-foreground">Answered {timeAgo(a.last_message_at)}</span>
            ),
        },
      ]}
    />
  );
}

function Customers({ rows }: { rows: Served[] }) {
  const navigate = useNavigate();
  return (
    <DataTable
      label="How clients' customers are being served"
      rows={rows}
      rowKey={(r) => r.business_id}
      onRowClick={(r) =>
        navigate(
          r.with_us
            ? { to: "/desk" as string, search: { tab: "work", house: r.business_id } as never }
            : { to: "/desk/clients" as string, search: { business: r.business_id } as never },
        )
      }
      empty={
        <EmptyState
          icon={<CheckCircle2 className="size-6" />}
          title="No customer is waiting"
          body="When a client's customer waits for an answer, that business shows here. You see numbers, never their words."
        />
      }
      columns={[
        {
          header: "Business",
          cell: (r) => (
            <span className="inline-flex flex-wrap items-center gap-2 font-medium">
              {r.name}
              {r.practice ? <Badge>Practice</Badge> : null}
            </span>
          ),
        },
        { header: "Waiting", align: "right", cell: (r) => formatNumber(r.open) },
        {
          header: "Late",
          align: "right",
          cell: (r) => (r.late ? <Badge tone="critical">{formatNumber(r.late)}</Badge> : "0"),
        },
        {
          header: "Longest wait",
          align: "right",
          wide: true,
          cell: (r) => (r.oldest_minutes == null ? "—" : formatWait(r.oldest_minutes)),
        },
        {
          header: "With us",
          align: "right",
          cell: (r) => (r.with_us ? <Badge tone="accent">{formatNumber(r.with_us)}</Badge> : "0"),
        },
        { header: "Solved in 7 days", align: "right", wide: true, cell: (r) => formatNumber(r.solved_week) },
      ]}
    />
  );
}
