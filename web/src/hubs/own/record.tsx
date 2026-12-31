/** One own thing: what it says, where it stands, what it belongs to, what hangs on it, and what can be done to it. */
import { ChevronRight, EllipsisVertical, Pencil, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Facts, Loaded, Section } from "@/components/kit";
import { ownPath, touched, useChange } from "@/components/own/data";
import { type Acted, ActForm, OwnForm } from "@/components/own/form";
import { PointingCard } from "@/components/own/on";
import type { Leading, OwnAction, OwnKind, OwnMap, OwnRecord } from "@/components/own/types";
import { inWords, Shown } from "@/components/own/values";
import { WaitsHere } from "@/components/review";
import { Button, Card, EmptyState, PageHeader } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { ThingLink } from "@/hubs/business/parts";
import { ApiError, api, errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Back } from "./list";

export function RecordPage({ bid, map, id }: { bid: string; map: OwnMap; id: string }) {
  const q = useApi<OwnRecord>(bpath(bid, `/map/thing/${encodeURIComponent(id)}`));
  if (q.error instanceof ApiError && [404, 422].includes(q.error.status)) {
    return (
      <div>
        <Back to={ownPath(bid)} label="Your own records" />
        <Card>
          <EmptyState
            title="This isn't here"
            body="It may have been taken away. What was taken away can be put back for 30 days, from its list."
          />
        </Card>
      </div>
    );
  }
  return (
    <Loaded query={q} rows={6}>
      {(r) => {
        const kind = map.kinds.find((k) => k.key === r.kind);
        return kind ? <One bid={bid} map={map} kind={kind} r={r} /> : null;
      }}
    </Loaded>
  );
}

const SHOWN_ACTIONS = 2;

function One({ bid, map, kind, r }: { bid: string; map: OwnMap; kind: OwnKind; r: OwnRecord }) {
  const [changing, setChanging] = useState(false);
  const [doing, setDoing] = useState<OwnAction | null>(null);
  const navigate = useNavigate();
  const stands = kind.details.find((d) => d.key === kind.stands);
  const told = (a: Acted) => {
    setDoing(null);
    toast.success(a.status === "waiting" ? "It waits for a yes" : "Done");
  };
  const act = useAction((a: OwnAction) => api.post<Acted>(bpath(bid, `/map/thing/${r.id}/actions/${a.key}`), {}), {
    invalidate: [...touched(bid), bpath(bid, "/decisions"), bpath(bid, "/cockpit")],
    onSuccess: told,
  });
  const away = useAction(() => api.delete(bpath(bid, `/map/thing/${r.id}`)), {
    invalidate: touched(bid),
    success: "Taken away. You can put it back for 30 days.",
    onSuccess: () => navigate({ to: ownPath(bid) as string, search: { kind: kind.key } as never }),
  });
  const press = (a: OwnAction) => (a.asks.length || a.adds ? setDoing(a) : act.mutate(a));
  const remove = async () => {
    const sure = await ask({
      title: `Take away ${r.name}?`,
      body: "It leaves every list at once. You can put it back for 30 days.",
      confirmLabel: "Take it away",
      destructive: true,
    });
    if (sure) away.mutate();
  };
  const long = kind.details.filter((d) => d.type === "long_text" && r.values[d.key]);
  const short = kind.details.filter((d) => d.type !== "long_text" && d !== stands);
  const empty = short.filter((d) => !inWords(d, r.values[d.key], map.people));
  return (
    <div>
      <Back to={ownPath(bid)} search={{ kind: kind.key }} label={kind.many} />
      <PageHeader
        title={r.name}
        subtitle={kind.title}
        actions={
          r.may_change ? (
            <>
              {r.actions.slice(0, SHOWN_ACTIONS).map((a) => (
                <Button
                  key={a.key}
                  title={a.what || undefined}
                  loading={act.isPending && act.variables?.key === a.key}
                  onClick={() => press(a)}
                >
                  {a.title}
                </Button>
              ))}
              <Button icon={<Pencil className="size-4" />} onClick={() => setChanging(true)}>
                Change
              </Button>
              <Menu>
                <MenuTrigger
                  aria-label="More"
                  className="grid size-9 place-items-center rounded-lg text-foreground/80 hover:bg-accent pointer-coarse:size-11"
                >
                  <EllipsisVertical className="size-4" aria-hidden />
                </MenuTrigger>
                <MenuContent align="end">
                  {r.actions.slice(SHOWN_ACTIONS).map((a) => (
                    <MenuItem key={a.key} onClick={() => press(a)}>
                      {a.title}
                    </MenuItem>
                  ))}
                  <MenuItem danger onClick={remove}>
                    <Trash2 aria-hidden /> Take away
                  </MenuItem>
                </MenuContent>
              </Menu>
            </>
          ) : null
        }
      />
      {r.waiting.map((card) => (
        <WaitsHere key={card} bid={bid} id={card} className="mb-4" />
      ))}
      {stands ? <Stands bid={bid} r={r} detail={stands} /> : null}
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <div className="min-w-0">
          <Section title="What it says" className="mb-0">
            <Facts
              rows={short
                .filter((d) => !empty.includes(d))
                .map((d) => [d.title, <Shown key={d.key} detail={d} value={r.values[d.key]} people={map.people} />])}
            />
            {long.map((d) => (
              <div key={d.key} className="mt-4">
                <p className="mb-1 text-[13px] text-muted-foreground">{d.title}</p>
                <p className="max-h-80 overflow-y-auto rounded-xl bg-muted px-3.5 py-2.5 text-sm leading-relaxed break-words whitespace-pre-wrap">
                  {String(r.values[d.key])}
                </p>
              </div>
            ))}
            {empty.length ? (
              <p className="mt-3 text-[13px] text-muted-foreground">
                Not filled in: {empty.map((d) => d.title).join(", ")}
              </p>
            ) : null}
            <p className="mt-3 text-[13px] text-muted-foreground">
              Added {formatDateTime(r.at)}
              {r.changed_at && r.changed_at.slice(0, 16) !== r.at.slice(0, 16)
                ? `, last changed ${formatDateTime(r.changed_at)}`
                : ""}
            </p>
          </Section>
        </div>
        <div className="flex min-w-0 flex-col gap-5">
          <Belongs bid={bid} map={map} links={r.links.out} />
          {r.links.in.map((g) => (
            <PointingCard key={g.link} bid={bid} map={map} group={g} from={{ id: r.id, name: r.name }} />
          ))}
        </div>
      </div>
      {changing ? (
        <OwnForm bid={bid} kind={kind} people={map.people} record={r} open onClose={() => setChanging(false)} />
      ) : null}
      {doing ? (
        <ActForm bid={bid} record={r} action={doing} people={map.people} onClose={() => setDoing(null)} onDone={told} />
      ) : null}
    </div>
  );
}

/** Where it stands, and one press to say it stands somewhere else. */
function Stands({ bid, r, detail }: { bid: string; r: OwnRecord; detail: OwnKind["details"][number] }) {
  const move = useChange(bid, r.id);
  const at = r.values[detail.key];
  const choices = detail.choices.filter((c) => !c.hidden || c.key === at);
  return (
    <fieldset className="mb-5">
      <legend className="mb-1.5 text-[13px] text-muted-foreground">{detail.title}</legend>
      <div className="flex flex-wrap gap-1.5">
        {choices.map((c) => {
          const here = c.key === at;
          return (
            <button
              key={c.key}
              type="button"
              aria-pressed={here}
              disabled={!r.may_change || move.isPending || (c.hidden && !here)}
              onClick={() => !here && move.mutate({ values: { [detail.key]: c.key } })}
              className={cn(
                "min-h-8 rounded-full px-3.5 text-[13px] font-medium pointer-coarse:min-h-10",
                here ? "bg-brand-fill text-white" : "bg-muted text-foreground/80 hover:bg-accent",
              )}
            >
              {c.title}
            </button>
          );
        })}
      </div>
      {move.error ? (
        <p role="alert" className="mt-1.5 text-[13px] text-destructive">
          {errorMessage(move.error)}
        </p>
      ) : null}
    </fieldset>
  );
}

function Belongs({ bid, map, links }: { bid: string; map: OwnMap; links: Leading[] }) {
  const some = links.filter((l) => l.items.length);
  if (!some.length) return null;
  const row = "flex min-h-12 items-center gap-3 px-5 py-2.5 hover:bg-muted";
  return (
    <Section title="Belongs to" flush className="mb-0">
      <ul className="divide-y divide-border border-t border-border">
        {some.flatMap((l) =>
          l.items.map((x) => {
            const inside = (
              <>
                <span className="min-w-0 flex-1 text-sm font-medium break-words">{x.name}</span>
                <span className="text-end text-[13px] text-foreground/80">{l.title}</span>
                <ChevronRight className="size-4 shrink-0 text-muted-foreground rtl:rotate-180" aria-hidden />
              </>
            );
            return (
              <li key={l.link + x.id}>
                {map.kinds.some((k) => k.key === l.kind) ? (
                  <Link to={ownPath(bid, x.id) as string} className={row}>
                    {inside}
                  </Link>
                ) : (
                  <ThingLink bid={bid} kind={l.kind} id={x.id} className={row}>
                    {inside}
                  </ThingLink>
                )}
              </li>
            );
          }),
        )}
      </ul>
    </Section>
  );
}
