/** The permanent record: everything that ever happened, in order. Nothing in it can be changed or taken out. */
import { ScrollText, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { DataTable, Facts, Loaded, Section, useParam } from "@/components/kit";
import { Button, Card, EmptyState, Select, Sheet } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Go, homeOf, Notice, plainValue, ThingLink, useNames, useWords } from "./parts";
import type { Entry, Verified } from "./types";
import { oneCalled, propertyWord } from "./words";

const PAGE = 30;
const DEPARTMENTS = [
  "gtm",
  "finance",
  "ops",
  "success",
  "people",
  "legal",
  "compliance",
  "admin",
  "product",
  "strategy",
  "network",
  "spine",
];

export function RecordTab({ bid }: { bid: string }) {
  const words = useWords(bid);
  const navigate = useNavigate();
  const [department] = useParam("department");
  const [event] = useParam("event");
  const [about] = useParam("about");
  const [aboutId] = useParam("about_id");
  const [pages, setPages] = useState<number[]>([]);
  const [open, setOpen] = useState<Entry | null>(null);
  const events = Object.entries(words.events)
    .filter(([k]) => k.startsWith(`${department}.`))
    .sort((a, b) => a[1].localeCompare(b[1]));
  const filter = [
    event ? `&type=${encodeURIComponent(event)}` : department ? `&type=${encodeURIComponent(`${department}.`)}` : "",
    aboutId ? `&subject_id=${encodeURIComponent(aboutId)}` : "",
  ].join("");
  /** What is shown lives in the address, so a link to it and Back both work. */
  const show = (search: Record<string, string | undefined>) => {
    setPages([]);
    navigate({ to: ".", search: { tab: "record", ...search } as never, replace: true });
  };
  const same = { about, about_id: aboutId };
  return (
    <>
      <Verify bid={bid} />
      <div className="mb-4 flex flex-wrap gap-3">
        <Select
          className="w-full sm:w-64"
          aria-label="Department"
          value={department ?? ""}
          onChange={(e) => show({ ...same, department: e.target.value || undefined })}
        >
          <option value="">Every department</option>
          {DEPARTMENTS.map((d) => (
            <option key={d} value={d}>
              {words.department(d)}
            </option>
          ))}
        </Select>
        {department ? (
          <Select
            className="w-full sm:w-80"
            aria-label="What happened"
            value={event ?? ""}
            onChange={(e) => show({ ...same, department, event: e.target.value || undefined })}
          >
            <option value="">Anything that happened</option>
            {events.map(([k, text]) => (
              <option key={k} value={k}>
                {text}
              </option>
            ))}
          </Select>
        ) : null}
      </div>
      {aboutId ? (
        <Notice>
          Only what is about one record{about ? ` (${oneCalled(about, words.kind(about)).toLowerCase()})` : ""}.{" "}
          <ThingLink bid={bid} kind={about ?? "client"} id={aboutId}>
            Open it
          </ThingLink>{" "}
          <Button variant="plain" className="ms-3 text-sm" onClick={() => show({ department, event })}>
            Show everything
          </Button>
        </Notice>
      ) : null}
      <Card className="overflow-hidden">
        <Entries key={filter} bid={bid} filter={filter} pages={pages} setPages={setPages} onOpen={setOpen} />
      </Card>
      <EntrySheet bid={bid} entry={open} onClose={() => setOpen(null)} />
    </>
  );
}
function Entries({
  bid,
  filter,
  pages,
  setPages,
  onOpen,
}: {
  bid: string;
  filter: string;
  pages: number[];
  setPages: (p: number[]) => void;
  onOpen: (e: Entry) => void;
}) {
  return [null, ...pages].map((before, i) => (
    <EntryPage
      key={before ?? "first"}
      bid={bid}
      path={`/ledger?limit=${PAGE}${filter}${before ? `&before_seq=${before}` : ""}`}
      onOpen={onOpen}
      onMore={i === pages.length ? (next) => setPages([...pages, next]) : undefined}
    />
  ));
}

function EntryPage({
  bid,
  path,
  onOpen,
  onMore,
}: {
  bid: string;
  path: string;
  onOpen: (e: Entry) => void;
  onMore?: (before: number) => void;
}) {
  const q = useApi<{ items: Entry[]; next_before_seq: number | null }>(bpath(bid, path));
  const words = useWords(bid);
  const who = useActor(bid);
  return (
    <Loaded query={q} rows={6}>
      {(d) => (
        <DataTable
          label="The permanent record"
          rows={d.items}
          rowKey={(e) => String(e.seq)}
          onRowClick={onOpen}
          hasMore={d.next_before_seq !== null && !!onMore}
          onMore={() => d.next_before_seq && onMore?.(d.next_before_seq)}
          columns={[
            { header: "What happened", cell: (e) => <span className="font-medium">{words.event(e.type)}</span> },
            { header: "Who", cell: (e) => <span className="text-foreground/80">{who(e)}</span> },
            {
              header: "When",
              cell: (e) => (
                <span className="whitespace-nowrap text-foreground/80">{formatDateTime(e.occurred_at)}</span>
              ),
            },
          ]}
          empty={
            <EmptyState
              icon={<ScrollText className="size-5" />}
              title="Nothing like this happened yet"
              body="Choose another department, or look at everything."
            />
          }
        />
      )}
    </Loaded>
  );
}

function useActor(bid: string) {
  const words = useWords(bid);
  const name = useNames(bid);
  return (e: Entry): string => {
    if (e.actor_type === "user") return name(e.actor_id);
    if (e.actor_type !== "agent") return "By itself, on schedule";
    const skill = e.actor_id?.startsWith("pack:") ? words.skill(e.actor_id.slice(5)) : null;
    return skill ? `The AI (${skill})` : "The AI";
  };
}

function EntrySheet({ bid, entry, onClose }: { bid: string; entry: Entry | null; onClose: () => void }) {
  const words = useWords(bid);
  const who = useActor(bid);
  if (!entry) return null;
  const { subject_type: kind, subject_id: id } = entry;
  const home = kind && id ? homeOf(bid, kind, id) : null;
  const known = kind ? words.kind(kind) : undefined;
  const currency = typeof entry.data.currency === "string" ? entry.data.currency : null;
  const facts = Object.entries(entry.data)
    .map(([k, v]): [string, string | null] => [propertyWord(k), plainValue(k, v, currency)])
    .filter(([, v]) => v !== null);
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={words.event(entry.type)}
      subtitle={formatDateTime(entry.occurred_at)}
    >
      <Facts
        rows={[
          ["Who", who(entry)],
          [
            "About",
            kind && id && known ? (
              <ThingLink key="map" bid={bid} kind={kind} id={id}>
                {oneCalled(kind, known)}
              </ThingLink>
            ) : home ? (
              <Go key="home" to={home.to}>
                Open it in {home.label}
              </Go>
            ) : null,
          ],
          ...facts,
          ["Place in the record", formatNumber(entry.seq)],
          [
            "Seal",
            <span key="seal" className="font-mono text-[13px]">
              {entry.hash}
            </span>,
          ],
        ]}
      />
      <p className="mt-4 text-[13px] text-muted-foreground">
        Each entry is sealed together with the one before it. If anyone changed or removed one, every seal after it
        would stop matching.
      </p>
    </Sheet>
  );
}

function Verify({ bid }: { bid: string }) {
  const check = useAction(() => api.get<Verified>(bpath(bid, "/ledger/verify?everything=true")));
  const r = check.data;
  return (
    <Section
      title="Everything that ever happened"
      subtitle="Written once, by the platform. Nobody can change or remove an entry, not you and not us."
      action={
        <Button
          size="sm"
          icon={<ShieldCheck className="size-4" />}
          loading={check.isPending}
          onClick={() => check.mutate()}
        >
          Check that nothing was changed
        </Button>
      }
    >
      <div aria-live="polite" className="text-sm">
        {check.error ? (
          <p className="text-destructive">{errorMessage(check.error)}</p>
        ) : r ? (
          r.ok ? (
            <p className="text-success">
              Checked just now, from the first entry to the last: {formatNumber(r.checked)}. Nothing was changed or
              removed.
            </p>
          ) : (
            <p className="text-destructive">
              Something does not match{r.first_broken_seq ? `, first at entry ${formatNumber(r.first_broken_seq)}` : ""}
              . {r.problem ?? ""} Please tell us at once.
            </p>
          )
        ) : (
          <p className="text-foreground/80">Choose what to look at below, and open an entry to read it.</p>
        )}
      </div>
    </Section>
  );
}
