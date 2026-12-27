/** What an accountant, a lawyer or another licensed professional sees: cases to take, their own, and their details. */
import { Scale } from "lucide-react";
import { useState } from "react";
import {
  DataTable,
  FormSheet,
  HubPage,
  Loaded,
  LoadedList,
  MoneyInput,
  Section,
  Stat,
  Stats,
  useParam,
} from "@/components/kit";
import { Button, EmptyState, Field, PageHeader, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime, formatNumber, timeAgo } from "@/lib/format";
import { useAction, useApi, useList } from "@/lib/queries";
import { CasePage } from "./case";
import { desk } from "./meta";
import { ProfileForm } from "./profile";
import type { CaseLine, Profile, Waiting } from "./types";
import { CaseBadge, howSay, howWord, Note } from "./words";

export function Page() {
  const profile = useApi<Profile>("/api/v1/desk/profile", { refetchInterval: 60_000 });
  if (profile.error instanceof ApiError && profile.error.code === "not_a_professional") {
    return (
      <div>
        <PageHeader title={desk.title} subtitle="Work for licensed professionals, from the businesses here." />
        <ProfileForm profile={null} />
      </div>
    );
  }
  return <Loaded query={profile}>{(p) => (p.status === "verified" ? <Verified p={p} /> : <NotYet p={p} />)}</Loaded>;
}

function NotYet({ p }: { p: Profile }) {
  return (
    <div>
      <PageHeader title={desk.title} subtitle="Work for licensed professionals, from the businesses here." />
      <Note className="mb-5">
        {p.status === "suspended"
          ? "You can't take cases at the moment. Please get in touch with us."
          : "We are checking your licence. Cases show up here as soon as that is done."}
      </Note>
      <ProfileForm key={p.id} profile={p} />
    </div>
  );
}

function Verified({ p }: { p: Profile }) {
  const [open, setOpen] = useParam("case");
  const [business, request] = (open ?? "").split(".");
  if (business && request) {
    return <CasePage key={open} business={business} request={request} onBack={() => setOpen(null)} onOpen={setOpen} />;
  }
  return <Home p={p} open={(c) => setOpen(`${c.business_id}.${c.request_id}`)} />;
}

function Home({ p, open }: { p: Profile; open: (c: { business_id: string; request_id: string }) => void }) {
  const mine = useApi<{ items: CaseLine[] }>("/api/v1/desk/cases", { refetchInterval: 60_000 });
  const queue = useApi<{ items: Waiting[] }>("/api/v1/desk/queue", { refetchInterval: 60_000 });
  return (
    <HubPage
      title={desk.title}
      subtitle="Businesses ask, you take what suits you, and you sign it under your own licence."
      tabs={[
        { id: "mine", label: "Your cases", render: () => <Mine query={mine} open={open} /> },
        {
          id: "queue",
          label: "Waiting for someone",
          count: queue.data?.items.length,
          render: () => <Queue query={queue} open={open} />,
        },
        { id: "finished", label: "Finished", render: () => <Finished open={open} /> },
        { id: "details", label: "Your details", render: () => <ProfileForm key={p.status} profile={p} /> },
      ]}
    >
      <Stats>
        <Stat label="Your cases" value={formatNumber(mine.data?.items.length)} />
        <Stat label="Waiting for someone" value={formatNumber(queue.data?.items.length)} />
        <Stat
          label="Your rating"
          value={p.rating == null ? "—" : `${p.rating} of 5`}
          hint={
            p.ratings === 1
              ? "From 1 business"
              : p.ratings
                ? `From ${p.ratings} businesses`
                : "Nobody has rated you yet"
          }
        />
        <Stat
          label="Answers you missed"
          value={formatNumber(p.missed_response_times)}
          tone={p.missed_response_times ? "warning" : undefined}
          hint={p.missed_response_times ? "Past the time you promised" : "Always in time"}
        />
      </Stats>
    </HubPage>
  );
}

const columns = (withDate: boolean) => [
  {
    header: "Case",
    cell: (c: CaseLine) => (
      <span className="block max-w-md">
        <span className="block font-medium">{c.title}</span>
        <span className="block text-[13px] text-muted-foreground">{howWord(c)}</span>
      </span>
    ),
  },
  { header: "Status", cell: (c: CaseLine) => <CaseBadge status={c.status} /> },
  ...(withDate
    ? [
        {
          header: "Answer by",
          cell: (c: CaseLine) =>
            c.respond_by ? formatDateTime(c.respond_by) : c.status === "quoted" ? "Once they accept" : "No date",
        },
      ]
    : []),
];

type Query<T> = ReturnType<typeof useApi<{ items: T[] }>>;

function Mine({ query, open }: { query: Query<CaseLine>; open: (c: CaseLine) => void }) {
  return (
    <Section title="Your cases" subtitle="Soonest answer first." flush>
      <Loaded query={query}>
        {({ items }) => (
          <DataTable
            label="Your cases"
            rows={items}
            rowKey={(c) => c.request_id}
            onRowClick={open}
            columns={columns(true)}
            empty={
              <EmptyState
                icon={<Scale className="size-6" />}
                title="You have no cases"
                body="Take one under “Waiting for someone”. Cases from a business you look after every month come here by themselves."
              />
            }
          />
        )}
      </Loaded>
    </Section>
  );
}

function Finished({ open }: { open: (c: CaseLine) => void }) {
  const list = useList<CaseLine>("/api/v1/desk/cases?state=finished");
  return (
    <Section title="Finished" subtitle="Signed, handed back, ended or withdrawn. Newest first." flush>
      <LoadedList list={list}>
        {(rows) => (
          <DataTable
            label="Finished cases"
            rows={rows}
            rowKey={(c) => c.request_id}
            onRowClick={open}
            columns={columns(false)}
            hasMore={list.hasMore}
            onMore={list.more}
            loadingMore={list.loadingMore}
            empty={<EmptyState title="Nothing finished yet" body="What you signed is kept here." />}
          />
        )}
      </LoadedList>
    </Section>
  );
}

function Queue({
  query,
  open,
}: {
  query: Query<Waiting>;
  open: (c: { business_id: string; request_id: string }) => void;
}) {
  const [taking, setTaking] = useState<Waiting | null>(null);
  return (
    <Section
      title="Waiting for someone like you"
      subtitle="You see what a case is about once you take it. If it isn't for you, hand it back with a reason."
      flush
    >
      <Loaded query={query}>
        {({ items }) => (
          <DataTable
            label="Cases waiting for someone"
            rows={items}
            rowKey={(q) => q.request_id}
            empty={
              <EmptyState
                icon={<Scale className="size-6" />}
                title="Nothing is waiting"
                body="New cases for your kind of work, in your country, show up here."
              />
            }
            columns={[
              {
                header: "What they want",
                cell: (q) => (
                  <span className="block max-w-md">
                    <span className="block font-medium">{howWord(q)}</span>
                    <span className="block text-[13px] text-muted-foreground">{howSay(q.tier)}</span>
                  </span>
                ),
              },
              { header: "Asked", cell: (q) => timeAgo(q.waiting_since) },
              {
                header: "",
                align: "right",
                cell: (q) => (
                  <Button size="sm" variant="primary" onClick={() => setTaking(q)}>
                    Take it
                  </Button>
                ),
              },
            ]}
          />
        )}
      </Loaded>
      {taking ? <TakeSheet q={taking} onClose={() => setTaking(null)} open={open} /> : null}
    </Section>
  );
}

function TakeSheet({
  q,
  onClose,
  open,
}: {
  q: Waiting;
  onClose: () => void;
  open: (c: { business_id: string; request_id: string }) => void;
}) {
  const [price, setPrice] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const asks = !!price;
  const take = useAction(
    () =>
      api.post(
        `/api/v1/desk/cases/${q.business_id}/${q.request_id}/accept`,
        asks ? { quote_minor: price, quote_note: note.trim() } : {},
      ),
    {
      invalidate: ["/api/v1/desk"],
      success: asks ? "Your price is with them. You start when they accept." : "It's yours. Here is the case.",
      onSuccess: () => {
        onClose();
        open(q);
      },
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Take this case"
      subtitle={howWord(q)}
      submit={asks ? "Send your price" : "Take it without a price"}
      pending={take.isPending}
      onSubmit={() => take.mutate()}
    >
      <Field label="Your price" hint="You bill them yourself. Leave it empty to start at once with no price.">
        {(id) => <MoneyInput id={id} currency={q.currency} value={price} onChange={setPrice} />}
      </Field>
      {asks ? (
        <Field label="What the price covers">
          {(id) => (
            <Textarea
              id={id}
              className="min-h-16"
              maxLength={2000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          )}
        </Field>
      ) : null}
      <Note>
        {asks
          ? "They read your price first. Your time to answer starts when they accept it."
          : q.tier === 2
            ? "From now on their new cases of your kind come straight to you, until one of you ends it."
            : "Your time to answer starts now."}
      </Note>
    </FormSheet>
  );
}
