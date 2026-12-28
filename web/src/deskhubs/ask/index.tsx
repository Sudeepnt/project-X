/**
 * The desk's "ask" page: one of our own people picks a business they look after, sees what the simulation
 * thinks about it, asks a what-if, and reads what the desk asked before. The owner of the business sees every
 * question asked here, and who asked it.
 */
import { Building2, Telescope } from "lucide-react";
import { useId, useState } from "react";
import { Section, useParam } from "@/components/kit";
import { Card, EmptyState, Input, PageHeader, Select, Skeleton } from "@/components/ui";
import { useApi } from "@/lib/queries";
import type { OpinionAction } from "@/sim";
import { AskPanel, deskPlace, Knows, OpinionsCard, QuestionHistory, useAsk, useOpinions, WorldAtDesk } from "@/sim";

interface Business {
  business_id: string;
  name: string;
  role?: string | null;
}
interface Businesses {
  items: Business[];
  more?: boolean;
}

const ROLE: Record<string, string> = { primary: "you look after it", backup: "you are the backup" };

function option(b: Business): string {
  const role = b.role ? ROLE[b.role] : null;
  return role ? `${b.name} (${role})` : b.name;
}

function OneBusiness({ bid }: { bid: string }) {
  const place = deskPlace(bid);
  const view = useOpinions(place);
  const [open, setOpen] = useState<string | null>(null);
  const [send, setSend] = useState<{ n: number; text: string }>();
  const ask = useAsk(place, (q) => setOpen(q.id));
  const tryIt = (a: OpinionAction) => {
    if (ask.isPending) return;
    ask.mutate(a.what ? { text: a.ask ?? a.label ?? "", what: a.what } : { text: a.ask ?? "" });
  };
  const name = view.data?.business?.name;
  return (
    <div className="space-y-5">
      <AskPanel
        place={place}
        open={open}
        onOpen={setOpen}
        send={send}
        ideas={view.data?.can_ask ?? []}
        placeholder="What if they stop their biggest campaign?"
        note="The owner of this business can see what you ask, and that it was you. Answers are estimates from their own records, not advice."
      />
      <OpinionsCard
        place={place}
        onTry={tryIt}
        always
        title={name ? `What the simulation thinks about ${name}` : "What the simulation thinks"}
        subtitle="Written for the owner, from the business's own records. Estimates with their chance, not professional advice."
      />
      <WorldAtDesk place={place} busy={ask.isPending} onTry={(a) => !ask.isPending && ask.mutate(a)} />
      <Section title="Asked from the desk" subtitle="What our team asked about this business, newest first" flush>
        <QuestionHistory
          place={place}
          onAgain={(text) => setSend({ n: Date.now(), text })}
          empty="Questions the team asks about this business are kept here. The owner's own questions are theirs and are not shown."
        />
      </Section>
      <Knows place={place} />
    </div>
  );
}

export function Page() {
  const pick = useId();
  const find = useId();
  const [chosen, setChosen] = useParam("business");
  const [search, setSearch] = useState("");
  const path = `/api/v1/bench/what-if/businesses${search.trim() ? `?search=${encodeURIComponent(search.trim())}` : ""}`;
  const list = useApi<Businesses>(path);
  const items = list.data?.items ?? [];
  const offered = !!chosen && items.some((b) => b.business_id === chosen);
  // A business that is not on this person's round is not opened, even when its id is typed into the address.
  const show = chosen && (offered || (list.data && search.trim())) ? chosen : null;
  return (
    <div>
      <PageHeader
        title="Ask the simulation"
        subtitle="Try a what-if for a business you look after, before you suggest it to them."
      />
      {list.error ? (
        <Card>
          <EmptyState
            icon={<Telescope className="size-6" />}
            title="This is for people on the desk"
            body="Once you look after a business, you can ask the simulation about it here."
          />
        </Card>
      ) : !list.data ? (
        <Skeleton className="h-24 w-full" />
      ) : !items.length && !search.trim() ? (
        <Card>
          <EmptyState
            icon={<Building2 className="size-6" />}
            title="You don't look after a business yet"
            body="When a business is given to you, as its named person or as the backup, it shows up here."
          />
        </Card>
      ) : (
        <>
          <Card className="mb-5 p-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor={pick} className="mb-1.5 block text-[13px] font-medium">
                  Which business
                </label>
                <Select id={pick} value={show ?? ""} onChange={(e) => setChosen(e.target.value || null)}>
                  <option value="">Choose a business</option>
                  {items.map((b) => (
                    <option key={b.business_id} value={b.business_id}>
                      {option(b)}
                    </option>
                  ))}
                </Select>
              </div>
              {list.data.more || search || items.length > 12 ? (
                <div>
                  <label htmlFor={find} className="mb-1.5 block text-[13px] font-medium">
                    Find by name
                  </label>
                  <Input
                    id={find}
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Type part of the name"
                  />
                  {list.data.more ? (
                    <p className="mt-1.5 text-xs text-muted-foreground">
                      There are more businesses than fit in the list. Type part of a name to find one.
                    </p>
                  ) : null}
                </div>
              ) : null}
            </div>
          </Card>
          {show && offered ? (
            <OneBusiness key={show} bid={show} />
          ) : (
            <Card>
              <EmptyState
                icon={<Telescope className="size-6" />}
                title="Choose a business to ask about"
                body="You will see what the simulation thinks about it today, and you can ask it a what-if."
              />
            </Card>
          )}
        </>
      )}
    </div>
  );
}
