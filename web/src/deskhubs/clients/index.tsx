/** The businesses this person looks after (staff: every one): what waits, who is on it, and one of them at a glance. */
import { Building2 } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { DataTable, LoadedList, Section, useParam } from "@/components/kit";
import { Badge, Card, EmptyState, Input, PageHeader, Segmented } from "@/components/ui";
import { Tile } from "@/components/ui/marks";
import { ApiError } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { useList, useMe } from "@/lib/queries";
import { ClientPage } from "./client";
import type { ClientRow, Person } from "./types";
import { CLIENTS, countryName, waited } from "./words";

export function Page() {
  const [open, setOpen] = useParam("business");
  if (open) return <ClientPage key={open} id={open} onBack={() => setOpen(null)} />;
  return <Everyone onOpen={setOpen} />;
}

function Who({ person }: { person: Person | null }) {
  if (!person) return <span className="text-warning">Nobody yet</span>;
  return <>{person.away ? `${person.name} (away)` : person.name}</>;
}

type Show = "all" | "waiting" | "nobody";

function Everyone({ onOpen }: { onOpen: (id: string) => void }) {
  const { data: me } = useMe();
  const staff = !!me?.user?.is_staff;
  const [asked, setShow] = useParam("show");
  const show: Show = asked === "waiting" || (asked === "nobody" && staff) ? asked : "all";
  const [text, setText] = useState("");
  const search = useDeferredValue(text.trim());
  const list = useList<ClientRow>(`${CLIENTS}?show=${show}${search ? `&search=${encodeURIComponent(search)}` : ""}`);
  const filtered = show !== "all" || !!search;

  if (list.error instanceof ApiError && list.error.status === 403) {
    return (
      <div>
        <PageHeader title="The businesses we look after" />
        <Card>
          <EmptyState
            icon={<Building2 className="size-6" />}
            title="This is for people on the desk"
            body="Once you look after a business, it shows up here."
          />
        </Card>
      </div>
    );
  }
  return (
    <div>
      <PageHeader
        title="The businesses we look after"
        subtitle={
          staff
            ? "Every business here, what waits for us in each, and who looks after it."
            : "The businesses you look after, or step in for when their person is away."
        }
      />
      <Section title={staff ? "All businesses" : "Your businesses"} flush>
        <div className="flex flex-wrap items-center gap-3 px-5 pb-4">
          <Input
            aria-label="Find a business by name"
            placeholder="Find by name"
            className="w-full sm:w-60"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <Segmented<Show>
            size="sm"
            value={show}
            onChange={(v) => setShow(v === "all" ? null : v)}
            options={[
              { value: "all", label: "All" },
              { value: "waiting", label: "Work waiting" },
              ...(staff ? [{ value: "nobody" as const, label: "Nobody on it" }] : []),
            ]}
          />
        </div>
        <LoadedList list={list}>
          {(rows) => (
            <DataTable
              label="Businesses"
              rows={rows}
              rowKey={(r) => r.business_id}
              onRowClick={(r) => onOpen(r.business_id)}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                filtered ? (
                  <EmptyState
                    icon={<Building2 className="size-6" />}
                    title={
                      search
                        ? "No business by that name"
                        : show === "nobody"
                          ? "Every business has someone"
                          : "No work is waiting"
                    }
                    body={
                      search
                        ? "Try a shorter part of the name, or look at all of them."
                        : show === "nobody"
                          ? "A new business shows up here until you choose who looks after it."
                          : "When a business sends us work, it shows up here."
                    }
                  />
                ) : (
                  <EmptyState
                    icon={<Building2 className="size-6" />}
                    title={staff ? "No businesses yet" : "You don't look after a business yet"}
                    body={
                      staff
                        ? "A business shows up here when it signs up."
                        : "When one is given to you, as its person or as the one who steps in, it shows up here."
                    }
                  />
                )
              }
              columns={[
                {
                  header: "Business",
                  cell: (r) => (
                    <span className="flex min-w-0 items-center gap-3">
                      <Tile name={r.name} />
                      <span className="min-w-0">
                        <span className="flex flex-wrap items-center gap-2 font-medium">
                          {r.name}
                          {r.practice ? <Badge>Practice</Badge> : null}
                        </span>
                        <span className="block text-[13px] font-normal text-muted-foreground">
                          {r.plan_name} plan, {countryName(r.country)}
                        </span>
                      </span>
                    </span>
                  ),
                },
                {
                  header: "Waiting for us",
                  cell: (r) =>
                    r.waiting ? (
                      <span>
                        <Badge tone={(r.oldest_minutes ?? 0) >= 120 ? "critical" : "warning"}>
                          {formatNumber(r.waiting)}
                        </Badge>{" "}
                        <span className="text-[13px] text-muted-foreground">
                          longest {waited(r.oldest_minutes ?? 0)}
                        </span>
                      </span>
                    ) : r.in_hand ? (
                      <span className="text-foreground/80">Someone is on it</span>
                    ) : (
                      <span className="text-muted-foreground">Nothing</span>
                    ),
                },
                {
                  header: "Looks after it",
                  cell: (r) => (!staff && r.my_role === "primary" ? "You" : <Who person={r.primary} />),
                },
                {
                  header: "Steps in",
                  cell: (r) => (!staff && r.my_role === "backup" ? "You" : <Who person={r.backup} />),
                },
                { header: "Finished, 7 days", align: "right", cell: (r) => formatNumber(r.done_lately) },
              ]}
            />
          )}
        </LoadedList>
      </Section>
    </div>
  );
}
