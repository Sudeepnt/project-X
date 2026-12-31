/** What a business's own map adds to a built-in thing (a customer, a job, an invoice): own details, and own things linked
 * to it. Nothing at all for a business that added none, so the page stays as it was. */
import { ChevronRight, Plus } from "lucide-react";
import { useState } from "react";
import { Facts, Section } from "@/components/kit";
import { Button } from "@/components/ui";
import { Link } from "@/lib/nav";
import { bpath, useApi } from "@/lib/queries";
import { ownPath, useOwnMap } from "./data";
import { aWord, DetailsForm, OwnForm } from "./form";
import type { Picked } from "./pick";
import type { OnThing, OwnKind, OwnMap, OwnRow, Pointing } from "./types";
import { inWords, Shown } from "./values";

/** A client and a person are the same record, seen from two sides. */
const kindsOf = (kind: string) => (kind === "client" || kind === "person" ? ["client", "person"] : [kind]);

export function OwnOn({ bid, kind, id, name }: { bid: string; kind: string; id: string; name: string }) {
  const map = useOwnMap(bid).data;
  const has = map && kindsOf(kind).some((k) => map.on.includes(k));
  const on = useApi<OnThing>(has ? bpath(bid, `/map/on/${kind}/${encodeURIComponent(id)}`) : null).data;
  const [changing, setChanging] = useState<string | null>(null);
  if (!map || !on) return null;
  const editing = on.details.find((d) => d.kind === changing);
  return (
    <>
      {on.details.map((d) => (
        <Section
          key={d.kind}
          title="Your own details"
          className="mb-0"
          action={
            on.may_change ? (
              <Button size="sm" onClick={() => setChanging(d.kind)}>
                Change
              </Button>
            ) : null
          }
        >
          {Object.keys(d.values).length ? (
            <Facts
              rows={d.details.map((x) => [
                x.title,
                <Shown key={x.key} detail={x} value={d.values[x.key]} people={map.people} />,
              ])}
            />
          ) : (
            <p className="text-sm text-muted-foreground">
              {d.details.map((x) => x.title).join(", ")}: nothing filled in yet.
            </p>
          )}
        </Section>
      ))}
      {on.linked.map((p) => (
        <PointingCard key={p.link} bid={bid} map={map} group={p} from={{ id, name }} />
      ))}
      {editing ? (
        <DetailsForm
          bid={bid}
          kind={editing.kind}
          id={id}
          details={editing.details}
          before={editing.values}
          people={map.people}
          open
          onClose={() => setChanging(null)}
        />
      ) : null}
    </>
  );
}

/** Own things that lead here, and one press to add another that already does. */
export function PointingCard({
  bid,
  map,
  group: g,
  from,
}: {
  bid: string;
  map: OwnMap;
  group: Pointing;
  from: Picked;
}) {
  const [adding, setAdding] = useState(false);
  const kind = map.kinds.find((k) => k.key === g.kind);
  if (!kind) return null;
  return (
    <Section
      title={g.title}
      flush
      className="mb-0"
      action={
        g.may_add ? (
          <Button
            size="sm"
            icon={<Plus className="size-4" />}
            onClick={() => setAdding(true)}
            aria-label={`Add ${aWord(g.one)}`}
          >
            Add
          </Button>
        ) : null
      }
    >
      {g.items.length ? (
        <ul className="divide-y divide-border border-t border-border">
          {g.items.map((r) => (
            <li key={r.id}>
              <OwnRowLink bid={bid} kind={kind} row={r} people={map.people} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="border-t border-border px-5 py-3 text-sm text-muted-foreground">None yet.</p>
      )}
      {g.more ? (
        <p className="border-t border-border px-5 py-2.5 text-sm">
          <Link
            to={ownPath(bid) as string}
            search={{ kind: g.kind, to: from.id, of: from.name } as never}
            className="font-medium text-link underline-offset-4 hover:underline"
          >
            See all of them
          </Link>
        </p>
      ) : null}
      {adding ? (
        <OwnForm
          bid={bid}
          kind={kind}
          people={map.people}
          start={{ links: { [g.link]: [from] } }}
          open
          onClose={() => setAdding(false)}
        />
      ) : null}
    </Section>
  );
}

/** What stands beside a name in a short row: where it stands, else the first detail that has something to say. */
export function OwnRowLink({
  bid,
  kind,
  row,
  people,
}: {
  bid: string;
  kind: OwnKind;
  row: OwnRow;
  people: OwnMap["people"];
}) {
  const stands = kind.details.find((d) => d.key === kind.stands);
  const other = kind.details.find(
    (d) => d !== stands && d.type !== "long_text" && inWords(d, row.values[d.key], people),
  );
  return (
    <Link to={ownPath(bid, row.id) as string} className="flex min-h-12 items-center gap-3 px-5 py-2.5 hover:bg-muted">
      <span className="min-w-0 flex-1 text-sm font-medium break-words">{row.name}</span>
      {other ? (
        <span className="max-w-[45%] truncate text-end text-[13px] text-foreground/80">
          {inWords(other, row.values[other.key], people)}
        </span>
      ) : null}
      {stands ? <Shown detail={stands} value={row.values[stands.key]} people={people} /> : null}
      <ChevronRight className="size-4 shrink-0 text-muted-foreground rtl:rotate-180" aria-hidden />
    </Link>
  );
}
