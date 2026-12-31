/**
 * The map editor: what a business works with, how it links, and what can be done to it, changed without a developer.
 * The same screen for the business (tucked away under "How it connects") and for our people (from the client's page).
 * Every change is kept as a draft at once; nothing is live until it is published.
 */
import { useQueryClient } from "@tanstack/react-query";
import { History, List, Map as MapSign, Plus, Trash2 } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Loaded } from "@/components/kit";
import { WaitsHere } from "@/components/review";
import { Badge, Button, Card, EmptyState, Segmented, Select, Sheet, Spinner } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { ApiError, api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import { drawn, nameOf, shownDetails, shownKinds, shownLinks } from "./edit";
import { Wrong } from "./parts";
import { PublishSheet, VersionsSheet } from "./publish";
import { linksFrom, type Open, ThingSheet } from "./thing";
import type { Editing, Piece, Shape, Side } from "./types";

const Canvas = lazy(() => import("./canvas"));

type Shown = "publish" | "versions" | "pieces" | null;

export function MapEditor({
  base,
  side,
  bid,
  refresh = [],
  showVersions,
}: {
  /** The editor's address on the server: the business's own, or a client's at our desk. */
  base: string;
  side: Side;
  /** The business, when it is the business's own side: its yes to a change of ours can be given here. */
  bid?: string;
  /** What else reads the map and has to be read again once it is published. */
  refresh?: string[];
  /** Opened from a notice about a change: the versions, with the way back. */
  showVersions?: boolean;
}) {
  const q = useApi<Editing>(base);
  return (
    <Loaded query={q} rows={8}>
      {(e) => <Work e={e} base={base} side={side} bid={bid} refresh={[base, ...refresh]} showVersions={showVersions} />}
    </Loaded>
  );
}

const narrow = () => window.matchMedia?.("(max-width: 767px)").matches ?? false;

function Work({
  e,
  base,
  side,
  bid,
  refresh,
  showVersions,
}: {
  e: Editing;
  base: string;
  side: Side;
  bid?: string;
  refresh: string[];
  showVersions?: boolean;
}) {
  // A picture this wide says nothing on a phone, so there it starts as a list.
  const [view, setView] = useState<"map" | "list">(() => (narrow() ? "list" : "map"));
  const [open, setOpen] = useState<Open | null>(null);
  const [shown, setShown] = useState<Shown>(showVersions ? "versions" : null);
  const [next, setNext] = useState<{ rev: number; step: (e: Editing) => void } | null>(null);
  const cache = useQueryClient();
  const kept = useAction((shape: Shape) => api.put<Editing>(base, { shape, rev: e.rev }), {
    quiet: true,
    onSuccess: (after) => cache.setQueryData([base], after),
  });
  const away = useAction(() => api.delete(base), { invalidate: [base], success: "Thrown away" });
  const save = (shape: Shape, step?: (e: Editing) => void) =>
    kept.mutate(shape, {
      onSuccess: (after) => step && setNext({ rev: after.rev, step }),
      onError: (error) => {
        if (!(error instanceof ApiError && error.status === 409)) return;
        toast.error(error.message);
        cache.invalidateQueries({ queryKey: [base] });
      },
    });
  // The next step (back to the thing, or out of the sheet) waits until the page holds the kept map.
  useEffect(() => {
    if (next?.rev !== e.rev) return;
    next.step(e);
    setNext(null);
  }, [next, e]);
  const go = useCallback(
    (to: Open | null) => {
      kept.reset();
      setOpen(to);
    },
    [kept.reset],
  );
  const press = useCallback((kind: string) => go({ at: "thing", kind }), [go]);
  const link = useCallback(
    (from: string, to: string) => {
      const next = linksFrom(from, to);
      if (next) go(next);
      else toast("One end of a link has to be a thing of your own. These two are built in.");
    },
    [go],
  );
  const links = e.shape.links;
  const line = useCallback(
    (id: string) => {
      const x = links.find((l) => l.id === id);
      if (x) go({ at: "link", kind: x.of, id });
    },
    [links, go],
  );
  const throwAway = async () => {
    const sure = await ask({
      title: "Throw away what isn't published?",
      body: "The map in use stays as it is.",
      confirmLabel: "Throw it away",
      destructive: true,
    });
    if (sure) away.mutate(undefined);
  };
  const kinds = shownKinds(e.shape);
  const waiting = e.draft?.asked?.state === "waiting";
  return (
    <div>
      {waiting && bid && e.draft?.asked ? (
        <WaitsHere bid={bid} id={e.draft.asked.id} className="mb-4">
          {e.draft.by || "Someone"} from Project X changed your map, as you see below. It takes something with records
          out of sight, or shows something to more people, so it is yours to decide. The card says what exactly.
        </WaitsHere>
      ) : null}
      {e.draft && !(waiting && bid) ? (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-accent px-4 py-3">
          <p className="min-w-0 text-sm">
            <span className="font-medium">
              {waiting ? "The owner is asked. Nothing has changed yet." : "Not published yet."}
            </span>{" "}
            <span className="text-foreground/80">
              Changed by {e.draft.by || "someone"}
              {e.draft.side === "projectx" && side === "client" ? " from Project X" : ""}
              {e.draft.at ? `, ${timeAgo(e.draft.at)}` : ""}.
              {waiting ? " Changing it again takes the question back." : ""}
              {e.draft.asked?.state === "no" ? " The owner said no to this change." : ""}
              {e.draft.asked?.state === "failed"
                ? " It couldn't be published as it was. Look at it and try again."
                : ""}
            </span>
          </p>
          <span className="flex flex-wrap gap-2">
            <Button variant="ghost" icon={<Trash2 className="size-4" />} loading={away.isPending} onClick={throwAway}>
              Throw away
            </Button>
            {waiting ? null : (
              <Button variant="primary" onClick={() => setShown("publish")}>
                Check and publish
              </Button>
            )}
          </span>
        </div>
      ) : null}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          <Button
            variant={e.draft ? "secondary" : "primary"}
            icon={<Plus className="size-4" />}
            onClick={() => go({ at: "new" })}
          >
            Add a thing
          </Button>
          <Button onClick={() => setShown("pieces")}>Start from a ready-made piece</Button>
          <Button variant="ghost" icon={<History className="size-4" />} onClick={() => setShown("versions")}>
            Versions
          </Button>
        </div>
        <Segmented
          value={view}
          onChange={setView}
          options={[
            {
              value: "map",
              label: (
                <span className="inline-flex items-center gap-1.5">
                  <MapSign className="size-3.5" aria-hidden /> Map
                </span>
              ),
            },
            {
              value: "list",
              label: (
                <span className="inline-flex items-center gap-1.5">
                  <List className="size-3.5" aria-hidden /> List
                </span>
              ),
            },
          ]}
        />
      </div>
      {open ? null : <Wrong error={kept.error} />}
      {view === "map" ? (
        <Card className="relative h-[max(26rem,calc(100dvh-21rem))] overflow-hidden">
          <Suspense
            fallback={
              <div className="grid size-full place-items-center">
                <Spinner />
              </div>
            }
          >
            <Canvas editing={e} onOpen={press} onLink={link} onLine={line} />
          </Suspense>
        </Card>
      ) : (
        <ListView e={e} onOpen={press} />
      )}
      <Under e={e} view={view} save={save} pending={kept.isPending} own={kinds.length} />
      {open ? (
        <ThingSheet
          editing={e}
          open={open}
          go={go}
          onClose={() => go(null)}
          save={save}
          pending={kept.isPending}
          error={kept.error}
        />
      ) : null}
      {shown === "publish" ? (
        <PublishSheet base={base} side={side} refresh={refresh} onClose={() => setShown(null)} />
      ) : null}
      {shown === "versions" ? (
        <VersionsSheet
          base={base}
          side={side}
          refresh={refresh}
          hasDraft={!!e.draft && !waiting}
          onClose={() => setShown(null)}
        />
      ) : null}
      {shown === "pieces" ? <PiecesSheet base={base} onClose={() => setShown(null)} /> : null}
    </div>
  );
}

/** Below the picture: how to read it, what was taken out, and the rest of what is built in. */
function Under({
  e,
  view,
  save,
  pending,
  own,
}: {
  e: Editing;
  view: "map" | "list";
  save: (s: Shape) => void;
  pending: boolean;
  own: number;
}) {
  const there = new Set(drawn(e).map((b) => b.kind));
  const rest = e.built_in
    .filter((b) => !there.has(b.kind))
    .map((b) => ({ kind: b.kind, name: nameOf(e, b.kind).many }))
    .sort((a, b) => a.name.localeCompare(b.name));
  const gone = e.shape.kinds.filter((k) => k.hidden);
  return (
    <div className="mt-3 flex flex-wrap items-start justify-between gap-x-8 gap-y-3">
      <p className="max-w-xl text-[13px] text-muted-foreground">
        {view === "map"
          ? own
            ? "Press a box to change it. Draw a line from the dot of one box to another to link them. What is yours has a coloured edge."
            : "These come with Project X and stay as they are. Add what only this business works with, and link it to them."
          : "Press one to change it."}
      </p>
      <div className="flex flex-wrap items-center gap-3">
        {gone.length ? (
          <Select
            aria-label="Bring back something that was taken out"
            className="w-auto max-w-60"
            value=""
            disabled={pending}
            onChange={(x) =>
              save({
                ...e.shape,
                kinds: e.shape.kinds.map((k) => (k.key === x.target.value ? { ...k, hidden: false } : k)),
                links: e.shape.links.map((l) =>
                  l.of === x.target.value || l.to === x.target.value ? { ...l, hidden: false } : l,
                ),
              })
            }
          >
            <option value="">Bring back…</option>
            {gone.map((k) => (
              <option key={k.key} value={k.key}>
                {k.many || k.title}
              </option>
            ))}
          </Select>
        ) : null}
        <Select
          aria-label="Show something else that is built in"
          className="w-auto max-w-60"
          value=""
          disabled={pending}
          onChange={(x) => save({ ...e.shape, shown: [...e.shape.shown, x.target.value] })}
        >
          <option value="">Show something built in…</option>
          {rest.map((b) => (
            <option key={b.kind} value={b.kind}>
              {b.name}
            </option>
          ))}
        </Select>
      </div>
    </div>
  );
}

/** The same map as words: for a keyboard, a screen reader and a phone. */
function ListView({ e, onOpen }: { e: Editing; onOpen: (kind: string) => void }) {
  const links = shownLinks(e.shape);
  const one = (kind: string) => {
    const name = nameOf(e, kind);
    const details = shownDetails(e.shape, kind);
    const mine = links.filter((x) => x.of === kind || x.to === kind);
    const n = e.records[kind] ?? 0;
    return (
      <li key={kind}>
        <button
          type="button"
          onClick={() => onOpen(kind)}
          className="block w-full px-4 py-3 text-start hover:bg-muted sm:px-5"
        >
          <span className="flex items-center justify-between gap-3">
            <span className="text-sm font-semibold break-words">{name.many}</span>
            {name.own ? (
              <span className="shrink-0 text-[13px] text-muted-foreground tabular">
                {n === 1 ? "1 record" : `${n.toLocaleString()} records`}
              </span>
            ) : (
              <Badge>Built in</Badge>
            )}
          </span>
          {details.length ? (
            <span className="mt-0.5 block text-[13px] text-foreground/80">
              <span className="text-muted-foreground">Details: </span>
              {details.map((d) => d.title).join(", ")}
            </span>
          ) : null}
          {mine.length ? (
            <span className="mt-0.5 block text-[13px] text-foreground/80">
              <span className="text-muted-foreground">Linked to: </span>
              {[...new Set(mine.map((x) => nameOf(e, x.of === kind ? x.to : x.of).many))].join(", ")}
            </span>
          ) : null}
        </button>
      </li>
    );
  };
  const own = shownKinds(e.shape);
  return (
    <div className="space-y-4">
      <Card className="overflow-hidden">
        <h2 className="px-4 pt-4 pb-2 text-[15px] font-semibold sm:px-5">What is yours</h2>
        {own.length ? (
          <ul className="divide-y divide-border border-t border-border">{own.map((k) => one(k.key))}</ul>
        ) : (
          <EmptyState title="Nothing yet" body="Add the first thing, or start from a ready-made piece." />
        )}
      </Card>
      <Card className="overflow-hidden">
        <h2 className="px-4 pt-4 pb-2 text-[15px] font-semibold sm:px-5">Built in, around it</h2>
        <ul className="divide-y divide-border border-t border-border">{drawn(e).map((b) => one(b.kind))}</ul>
      </Card>
    </div>
  );
}

function PiecesSheet({ base, onClose }: { base: string; onClose: () => void }) {
  const q = useApi<{ items: Piece[] }>(`${base}/pieces`);
  const add = useAction((key: string) => api.post(`${base}/pieces/${key}`), {
    invalidate: [base],
    quiet: true,
    success: "Added. Change it to fit, then publish.",
    onSuccess: onClose,
  });
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Ready-made pieces"
      subtitle="A starting point, not a finished answer: add one, then change its words, details and actions to fit this company."
    >
      <Wrong error={add.error} />
      <Loaded query={q} rows={4}>
        {({ items }) => (
          <ul className="divide-y divide-border">
            {items.map((p) => (
              <li key={p.key} className="flex items-start justify-between gap-4 py-4 first:pt-0">
                <div className="min-w-0">
                  <h3 className="text-sm font-semibold">{p.title}</h3>
                  <p className="mt-0.5 text-[13px] text-foreground/80">{p.what}</p>
                  <p className="mt-1 text-[13px] text-muted-foreground">{p.kinds.join(", ")}</p>
                </div>
                {p.there ? (
                  <Badge>On the map</Badge>
                ) : (
                  <Button
                    size="sm"
                    loading={add.isPending && add.variables === p.key}
                    disabled={add.isPending}
                    onClick={() => add.mutate(p.key)}
                    aria-label={`Add ${p.title}`}
                  >
                    Add
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Sheet>
  );
}
