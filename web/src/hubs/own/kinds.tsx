import { ChevronRight, Map as MapSign, Shapes } from "lucide-react";
import { ownPath } from "@/components/own/data";
import type { OwnMap } from "@/components/own/types";
import { Card, EmptyState, PageHeader } from "@/components/ui";
import { formatNumber } from "@/lib/format";
import { Link } from "@/lib/nav";
import { hub } from "./meta";

const press =
  "inline-flex h-9 items-center gap-2 rounded-lg bg-accent px-3.5 text-sm font-medium whitespace-nowrap hover:bg-muted pointer-coarse:h-11";

export function MapLink({ bid, children }: { bid: string; children: string }) {
  return (
    <Link to={`/b/${bid}/business` as string} search={{ tab: "links", map: "edit" } as never} className={press}>
      <MapSign className="size-4" aria-hidden /> {children}
    </Link>
  );
}

export function KindsPage({ bid, map, missing }: { bid: string; map: OwnMap; missing: boolean }) {
  return (
    <div>
      <PageHeader
        title={hub.title}
        subtitle="What only your business works with, kept here beside your customers, jobs and invoices, and linked to them."
        actions={map.may_edit_map && map.kinds.length ? <MapLink bid={bid}>Change the map</MapLink> : null}
      />
      {missing ? (
        <p className="mb-4 rounded-xl bg-muted px-4 py-3 text-sm text-foreground/80">
          That isn't on your map any more, or it isn't yours to see.
        </p>
      ) : null}
      {map.kinds.length ? (
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {map.kinds.map((k) => (
            <li key={k.key}>
              <Card className="h-full overflow-hidden">
                <Link
                  to={ownPath(bid) as string}
                  search={{ kind: k.key } as never}
                  className="flex h-full items-start gap-3 px-4 py-3.5 hover:bg-muted"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block text-[15px] font-semibold">{k.many}</span>
                    {k.what ? <span className="mt-0.5 block text-[13px] text-muted-foreground">{k.what}</span> : null}
                    <span className="mt-2 block text-[13px] text-foreground/80 tabular">
                      {k.count === 1 ? "1 so far" : k.count ? `${formatNumber(k.count)} so far` : "None yet"}
                      {k.private ? " · owner and admins only" : ""}
                    </span>
                  </span>
                  <ChevronRight className="mt-0.5 size-4 shrink-0 text-muted-foreground rtl:rotate-180" aria-hidden />
                </Link>
              </Card>
            </li>
          ))}
        </ul>
      ) : (
        <Card>
          <EmptyState
            icon={<Shapes className="size-6" />}
            title={map.may_edit_map ? "Nothing of your own yet" : "Nothing here for you yet"}
            body={
              map.may_edit_map
                ? "Some businesses work with things nobody else does: a law firm has cases, a studio has review rounds. The Project X team can add yours with you, or you add them yourself on the map."
                : "What your business adds to its own map, and belongs to your part of the work, shows here."
            }
            action={map.may_edit_map ? <MapLink bid={bid}>Open the map</MapLink> : undefined}
          />
        </Card>
      )}
    </div>
  );
}
