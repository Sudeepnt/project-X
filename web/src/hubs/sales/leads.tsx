/** The people who might buy: how well each fits, and whether a first email or a deal is under way. */

import { Plus, UserSearch } from "lucide-react";
import { useEffect, useState } from "react";
import { type Column, DataTable, FormSheet, Loaded, LoadedList, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Badge, Button, EmptyState, Segmented, Sheet } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useAction, useList } from "@/lib/queries";
import { spath, touched, useSettings } from "./data";
import { audiencePath, ownRecord } from "./links";
import { Go, NewPerson, Pill, personName, SearchBox, useGo, WordsInput } from "./parts";
import type { LeadRow, Overview, SalesSettings } from "./types";
import { emailWord } from "./words";

export function Fit({ score }: { score: number | null }) {
  if (score === null) return <span className="text-muted-foreground">Not looked up</span>;
  return (
    <Badge tone={score >= 60 ? "good" : "neutral"} className="tabular">
      {`${score} of 100`}
    </Badge>
  );
}

type Show = "all" | "good_fit" | "not_looked_up";

export function LeadsTab({ bid, info }: { bid: string; info: Overview }) {
  const go = useGo();
  const [show, setShow] = useState<Show>("all");
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const list = useList<LeadRow>(spath(bid, `/leads?show=${show}&limit=25${q ? `&q=${encodeURIComponent(q)}` : ""}`));
  const columns: Column<LeadRow>[] = [
    {
      header: "Who",
      cell: (p) => (
        <span>
          <span className="font-medium">{personName(p)}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">
            {[p.company ? p.name : null, p.job_title].filter(Boolean).join(", ") || p.email}
          </span>
        </span>
      ),
    },
    { header: "Fit", cell: (p) => <Fit score={p.fit_score} /> },
    {
      header: "First email",
      cell: (p) =>
        p.first_email ? <Pill word={emailWord(p.first_email)} /> : <span className="text-muted-foreground">None</span>,
    },
    {
      header: "Open deal",
      cell: (p) => p.deal?.title ?? <span className="text-muted-foreground">None</span>,
      wide: true,
    },
    { header: "Added", cell: (p) => <span className="whitespace-nowrap">{formatDate(p.created_at)}</span>, wide: true },
  ];
  const none =
    show === "all" && !q ? (
      <EmptyState
        icon={<UserSearch className="size-5" aria-hidden />}
        title="No leads yet"
        body="People who write to you from your site, or that you add, show here until they buy."
        action={
          <Button variant="primary" onClick={() => setAdding(true)}>
            Add a person
          </Button>
        }
      />
    ) : show === "not_looked_up" && !q ? (
      <EmptyState title="Everyone has been looked up" body="New people show here until you find out about them." />
    ) : (
      <EmptyState title="Nobody matches" body="Try another name, or look at everyone." />
    );
  return (
    <>
      <Section
        title="Leads"
        subtitle={
          <>
            People who have not bought yet. Everyone you know is in <Go to={audiencePath(bid)}>your audience</Go>.
          </>
        }
        action={
          <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
            Add a person
          </Button>
        }
        flush
      >
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-4">
          <Segmented<Show>
            value={show}
            onChange={setShow}
            options={[
              { value: "all", label: "Everyone" },
              { value: "good_fit", label: "Good fit" },
              { value: "not_looked_up", label: "Not looked up" },
            ]}
          />
          <SearchBox label="Find a person or a business" onSearch={setQ} />
        </div>
        <LoadedList list={list}>
          {(rows) => (
            <DataTable
              label="Leads"
              rows={rows}
              columns={columns}
              rowKey={(p) => p.id}
              under={(p) =>
                p.first_email?.status === "draft" && p.first_email.decision_id ? (
                  <CardHere bid={bid} id={p.first_email.decision_id} />
                ) : null
              }
              onRowClick={(p) => go(ownRecord(bid, p.id))}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={none}
            />
          )}
        </LoadedList>
      </Section>
      <WhoYouSellTo bid={bid} info={info} />
      <Sheet open={adding} onOpenChange={setAdding} title="Add a person" subtitle="Someone who might buy from you.">
        <NewPerson
          bid={bid}
          cancel="Cancel"
          onCancel={() => setAdding(false)}
          onDone={(p) => {
            setAdding(false);
            go(ownRecord(bid, p.id));
          }}
        />
      </Sheet>
    </>
  );
}

/* ------------------------------------------------------------------ who you sell to */

const few = (words: string[]) => (words.length ? words.join(", ") : "Nothing yet");

function WhoYouSellTo({ bid, info }: { bid: string; info: Overview }) {
  const settings = useSettings(bid);
  const [editing, setEditing] = useState(false);
  return (
    <Section
      title="Who you sell to"
      subtitle="Used to work out how well each person fits. Without it nobody scores above 20."
      action={
        <Button size="sm" disabled={!settings.data} onClick={() => setEditing(true)}>
          Change
        </Button>
      }
    >
      <Loaded query={settings} rows={2}>
        {(s) => (
          <>
            <dl className="grid gap-4 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-[13px] text-muted-foreground">Their job</dt>
                <dd className="mt-0.5">{few(s.titles)}</dd>
              </div>
              <div>
                <dt className="text-[13px] text-muted-foreground">Words about their business</dt>
                <dd className="mt-0.5">{few(s.keywords)}</dd>
              </div>
            </dl>
            <EditWho bid={bid} settings={s} open={editing} onClose={() => setEditing(false)} role={info.role} />
          </>
        )}
      </Loaded>
    </Section>
  );
}

function EditWho({
  bid,
  settings,
  open,
  onClose,
}: {
  bid: string;
  settings: SalesSettings;
  open: boolean;
  onClose: () => void;
  role: string;
}) {
  const [titles, setTitles] = useState(settings.titles);
  const [keywords, setKeywords] = useState(settings.keywords);
  // biome-ignore lint/correctness/useExhaustiveDependencies: start from what is saved each time the sheet opens
  useEffect(() => {
    if (!open) return;
    setTitles(settings.titles);
    setKeywords(settings.keywords);
  }, [open]);
  const save = useAction(() => api.patch(spath(bid, "/settings"), { titles, keywords }), {
    invalidate: touched(bid),
    success: "Saved. Look people up again to score them with this.",
    onSuccess: onClose,
  });
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Who you sell to"
      submit="Save"
      pending={save.isPending}
      onSubmit={() => save.mutate()}
    >
      <WordsInput
        label="Their job"
        hint="Press Enter after each one."
        placeholder="Office manager"
        value={titles}
        onChange={setTitles}
      />
      <WordsInput
        label="Words about their business"
        hint="Words you would find in its name or on its website. Press Enter after each one."
        placeholder="Hotel"
        value={keywords}
        onChange={setKeywords}
      />
    </FormSheet>
  );
}
