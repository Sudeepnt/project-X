/** One box of the map, open: its details, its links and its actions, each a press away from being changed. */
import { ArrowDown, ArrowLeft, ArrowUp, ChevronRight, Link2, Lock, Plus, Zap } from "lucide-react";
import type { ReactNode } from "react";
import { Badge, Button, Sheet } from "@/components/ui";
import { propertyWord } from "@/hubs/business/words";
import type { Detail } from "../own/types";
import { ActionForm } from "./action-form";
import { DetailForm } from "./detail-form";
import {
  bringBack,
  detailsOf,
  dropAction,
  dropDetail,
  dropKind,
  dropLink,
  isOwn,
  moveDetail,
  nameOf,
  newAction,
  newDetail,
  newLink,
  putAction,
  putDetail,
  putKind,
  putLink,
  setDetails,
  shownLinks,
  typeWord,
} from "./edit";
import { KindForm } from "./kind-form";
import { LinkForm } from "./link-form";
import { Wrong } from "./parts";
import type { Editing, MapAction, MapKind, MapLink, Shape } from "./types";

/** What the sheet shows: the thing itself, or one part of it being changed. */
export type Open =
  | { at: "thing"; kind: string }
  | { at: "words"; kind: string }
  | { at: "new" }
  | { at: "detail"; kind: string; id?: string }
  | { at: "link"; kind: string; id?: string; to?: string }
  | { at: "action"; kind: string; id?: string };

export function ThingSheet({
  editing: e,
  open,
  go,
  onClose,
  save,
  pending,
  error,
}: {
  editing: Editing;
  open: Open;
  go: (to: Open) => void;
  onClose: () => void;
  /** Keep the changed map as the draft; `then` runs once it is kept. */
  save: (s: Shape, then?: (e: Editing) => void) => void;
  pending: boolean;
  error: unknown;
}) {
  const kind = open.at === "new" ? "" : open.kind;
  const own = e.shape.kinds.find((k) => k.key === kind);
  const name = nameOf(e, kind);
  const home = () => go({ at: "thing", kind });
  const isPublished = (id?: string) => !!id && e.published.includes(id);
  const common = { pending, error, onCancel: open.at === "new" ? onClose : home };

  const inside = (title: string, form: ReactNode) => (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={title}
      subtitle={open.at === "new" ? "Something your business works with that isn't on the map yet." : undefined}
    >
      {open.at === "new" ? null : (
        <Button
          variant="ghost"
          size="sm"
          className="-mt-2 mb-3 -ms-2"
          icon={<ArrowLeft className="size-4 rtl:rotate-180" />}
          onClick={home}
        >
          {name.many}
        </Button>
      )}
      {form}
    </Sheet>
  );

  if (open.at === "new" || open.at === "words") {
    const k: MapKind | undefined = open.at === "new" ? undefined : own;
    return inside(
      k ? `Words for ${name.many.toLowerCase()}` : "Add a thing",
      <KindForm
        key={kind}
        editing={e}
        kind={k ?? NEW_KIND()}
        isNew={!k}
        {...common}
        onSave={(next) =>
          save(putKind(e.shape, next), (after) => {
            const made = after.shape.kinds.find((x) => x.id === next.id);
            if (made) go({ at: "thing", kind: made.key });
          })
        }
        onRemove={k ? () => save(dropKind(e.shape, k.key), onClose) : undefined}
      />,
    );
  }
  if (open.at === "detail") {
    const d = detailsOf(e.shape, kind).find((x) => x.id === open.id);
    return inside(
      d ? `Change “${d.title}”` : `Add a detail to ${name.many.toLowerCase()}`,
      <DetailForm
        key={open.id ?? "new"}
        detail={d ?? newDetail()}
        of={name.one}
        isNew={!d}
        published={isPublished(d?.id)}
        {...common}
        onSave={(next) => save(putDetail(e.shape, kind, next), home)}
        onRemove={() => d && save(dropDetail(e.shape, kind, d.id), home)}
      />,
    );
  }
  if (open.at === "link") {
    const x = e.shape.links.find((l) => l.id === open.id);
    return inside(
      x ? `Change the link “${x.title}”` : "Add a link",
      <LinkForm
        key={open.id ?? "new"}
        editing={e}
        link={x ?? newLink(kind, open.to ?? "")}
        isNew={!x}
        {...common}
        onSave={(next) => save(putLink(e.shape, next), home)}
        onRemove={() => x && save(dropLink(e.shape, x.id), home)}
      />,
    );
  }
  if (open.at === "action" && own) {
    const a = own.actions.find((v) => v.id === open.id);
    return inside(
      a ? `Change “${a.title}”` : `Add an action to ${name.many.toLowerCase()}`,
      <ActionForm
        key={open.id ?? "new"}
        editing={e}
        kind={own}
        action={a ?? newAction()}
        isNew={!a}
        {...common}
        onSave={(next) => save(putAction(e.shape, kind, next), home)}
        onRemove={() => a && save(dropAction(e.shape, kind, a.id), home)}
      />,
    );
  }
  return (
    <Thing editing={e} kind={kind} own={own} go={go} onClose={onClose} save={save} pending={pending} error={error} />
  );
}

const NEW_KIND = (): MapKind => {
  const id = newDetail().id;
  return {
    id,
    key: `own_${id}`,
    title: "",
    many: "",
    what: "",
    department: "ops",
    name_label: "Name",
    person: false,
    private: false,
    details: [],
    actions: [],
  };
};

/* ------------------------------------------------------------------ the thing itself */

const row = "flex min-h-11 w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-start text-sm hover:bg-muted";

function Group({ title, hint, add, children }: { title: string; hint?: string; add?: ReactNode; children: ReactNode }) {
  return (
    <section>
      <div className="mb-1 flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold">{title}</h3>
        {add}
      </div>
      {hint ? <p className="mb-1.5 text-[13px] text-muted-foreground">{hint}</p> : null}
      {children}
    </section>
  );
}
const None = ({ children }: { children: ReactNode }) => (
  <p className="rounded-lg bg-muted px-3 py-2.5 text-[13px] text-muted-foreground">{children}</p>
);

function Thing({
  editing: e,
  kind,
  own,
  go,
  onClose,
  save,
  pending,
  error,
}: {
  editing: Editing;
  kind: string;
  own: MapKind | undefined;
  go: (to: Open) => void;
  onClose: () => void;
  save: (s: Shape, then?: (e: Editing) => void) => void;
  pending: boolean;
  error: unknown;
}) {
  const name = nameOf(e, kind);
  const built = e.built_in.find((b) => b.kind === kind);
  const all = detailsOf(e.shape, kind);
  const details = all.filter((d) => !d.hidden);
  const links = shownLinks(e.shape).filter((x) => x.of === kind || x.to === kind);
  const actions = own?.actions.filter((a) => !a.hidden) ?? [];
  const n = e.records[kind] ?? 0;
  const out: { id: string; title: string; what: string; back: () => void }[] = [
    ...all
      .filter((d) => d.hidden)
      .map((d) => ({
        id: d.id,
        title: d.title,
        what: "detail",
        back: () => save(setDetails(e.shape, kind, bringBack(all, d.id))),
      })),
    ...e.shape.links
      .filter((x) => x.hidden && (x.of === kind || x.to === kind))
      .map((x) => ({
        id: x.id,
        title: x.of === kind ? x.title : x.back,
        what: "link",
        back: () => save({ ...e.shape, links: bringBack(e.shape.links, x.id) }),
      })),
    ...(own?.actions ?? [])
      .filter((a) => a.hidden)
      .map((a) => ({
        id: a.id,
        title: a.title,
        what: "action",
        back: () => own && save(putKind(e.shape, { ...own, actions: bringBack(own.actions, a.id) })),
      })),
  ];
  const adding = (at: "detail" | "link" | "action", label: string) => (
    <Button size="sm" icon={<Plus className="size-4" />} onClick={() => go({ at, kind } as Open)}>
      {label}
    </Button>
  );
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={name.many}
      subtitle={(own ? own.what : built?.what) || undefined}
    >
      <div className="space-y-7">
        <Wrong error={error} />
        {own ? (
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-foreground/80">
            <span>
              {n === 1 ? "1 record" : `${n.toLocaleString()} records`}, in{" "}
              {e.departments.find((d) => d.key === own.department)?.title ?? own.department}
              {own.private ? ", for the owner and admins only" : ""}
            </span>
            <Button variant="plain" onClick={() => go({ at: "words", kind })}>
              Change its words, or take it out
            </Button>
          </p>
        ) : (
          <p className="rounded-xl bg-muted px-3.5 py-2.5 text-[13px] text-foreground/80">
            Built in, so it stays as it is. You can add details of your own to it, and link your own things to it.
          </p>
        )}
        <Group title={own ? "Details" : "Your own details"} add={adding("detail", "Add a detail")}>
          {details.length || own ? (
            <ul className="-mx-2.5">
              {own ? (
                <li className="flex min-h-11 items-center gap-2.5 px-2.5 py-1.5 text-sm">
                  <span className="min-w-0 flex-1 font-medium">{own.name_label}</span>
                  <span className="text-[13px] text-muted-foreground">Its name, always there</span>
                </li>
              ) : null}
              {details.map((d, i) => (
                <DetailRow
                  key={d.id}
                  d={d}
                  onOpen={() => go({ at: "detail", kind, id: d.id })}
                  onUp={i ? () => save(moveDetail(e.shape, kind, d.id, -1)) : undefined}
                  onDown={i < details.length - 1 ? () => save(moveDetail(e.shape, kind, d.id, 1)) : undefined}
                  busy={pending}
                />
              ))}
            </ul>
          ) : (
            <None>
              None yet. It has these already: {[...new Set(built?.details.map(propertyWord))].slice(0, 8).join(", ")}.
            </None>
          )}
        </Group>
        <Group
          title="Links"
          add={own ? adding("link", "Add a link") : null}
          hint={own ? undefined : "To link something of yours here, open that thing and add a link from it."}
        >
          {links.length ? (
            <ul className="-mx-2.5">
              {links.map((x) => (
                <LinkRow key={x.id} x={x} e={e} from={kind} onOpen={() => go({ at: "link", kind: x.of, id: x.id })} />
              ))}
            </ul>
          ) : (
            <None>
              {own ? "None yet. What does it belong to? A customer, a job?" : "Nothing of yours is linked to it yet."}
            </None>
          )}
        </Group>
        {own ? (
          <Group title="Actions" add={adding("action", "Add an action")}>
            <p className="mb-1.5 text-[13px] text-muted-foreground">
              Adding, changing and taking away are always there. Add your own for what people do often.
            </p>
            {actions.length ? (
              <ul className="-mx-2.5">
                {actions.map((a) => (
                  <ActionRow key={a.id} a={a} onOpen={() => go({ at: "action", kind, id: a.id })} />
                ))}
              </ul>
            ) : null}
          </Group>
        ) : null}
        {out.length ? (
          <Group title="Taken out" hint="Out of sight, with everything filled in kept.">
            <ul>
              {out.map((x) => (
                <li key={x.id} className="flex min-h-11 items-center justify-between gap-3 text-sm">
                  <span className="min-w-0 break-words">
                    {x.title} <span className="text-[13px] text-muted-foreground">({x.what})</span>
                  </span>
                  <Button size="sm" disabled={pending} onClick={x.back} aria-label={`Bring back ${x.title}`}>
                    Bring back
                  </Button>
                </li>
              ))}
            </ul>
          </Group>
        ) : null}
        {own ? (
          <p className="text-[13px] text-muted-foreground">
            A program calls it{" "}
            <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[12.5px]">{e.names[own.key]}</code>
            {e.published.includes(own.id)
              ? ". That name is fixed now; the words above can change any time."
              : ". That is fixed once you publish."}
          </p>
        ) : null}
        {!own && e.shape.shown.includes(kind) && !links.length && !details.length ? (
          <Button
            variant="ghost"
            onClick={() => save({ ...e.shape, shown: e.shape.shown.filter((k) => k !== kind) }, onClose)}
          >
            Leave it off the picture
          </Button>
        ) : null}
      </div>
    </Sheet>
  );
}

function DetailRow({
  d,
  onOpen,
  onUp,
  onDown,
  busy,
}: {
  d: Detail;
  onOpen: () => void;
  onUp?: () => void;
  onDown?: () => void;
  busy: boolean;
}) {
  const small =
    "grid size-8 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground disabled:opacity-30 pointer-coarse:size-10";
  return (
    <li className="flex items-center">
      <button type="button" onClick={onOpen} className={`${row} min-w-0 flex-1`}>
        <span className="min-w-0 flex-1">
          <span className="block font-medium break-words">{d.title}</span>
          <span className="block text-[13px] text-muted-foreground">
            {[
              d.type === "choice"
                ? d.choices
                    .filter((c) => !c.hidden)
                    .map((c) => c.title)
                    .join(", ")
                : typeWord(d.type),
              d.required ? "has to be filled in" : "",
              d.unique ? "different for each" : "",
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </span>
        {d.stands ? <Badge tone="accent">Board</Badge> : null}
        {d.private ? (
          <Lock className="size-3.5 shrink-0 text-muted-foreground" aria-label="Owner and admins only" />
        ) : null}
      </button>
      <button type="button" className={small} disabled={!onUp || busy} onClick={onUp} aria-label={`Move ${d.title} up`}>
        <ArrowUp className="size-3.5" aria-hidden />
      </button>
      <button
        type="button"
        className={small}
        disabled={!onDown || busy}
        onClick={onDown}
        aria-label={`Move ${d.title} down`}
      >
        <ArrowDown className="size-3.5" aria-hidden />
      </button>
    </li>
  );
}

function LinkRow({ x, e, from, onOpen }: { x: MapLink; e: Editing; from: string; onOpen: () => void }) {
  const out = x.of === from;
  const other = nameOf(e, out ? x.to : x.of);
  const said = !out ? `Several: every ${other.one.toLowerCase()} that leads here` : x.many ? "One or more" : "One";
  return (
    <li>
      <button type="button" onClick={onOpen} className={row}>
        <Link2 className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        <span className="min-w-0 flex-1">
          <span className="block font-medium break-words">{out ? x.title : x.back}</span>
          <span className="block text-[13px] text-muted-foreground">
            {out ? `${said} ${(x.many ? other.many : other.one).toLowerCase()}` : said}
            {out && x.required ? " · has to be filled in" : ""}
          </span>
        </span>
        <ChevronRight className="size-4 shrink-0 text-muted-foreground rtl:rotate-180" aria-hidden />
      </button>
    </li>
  );
}

function ActionRow({ a, onOpen }: { a: MapAction; onOpen: () => void }) {
  const who = { anyone: "Anyone on the team", admin: "The owner and admins", owner: "Only the owner" }[a.who];
  return (
    <li>
      <button type="button" onClick={onOpen} className={row}>
        <Zap className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        <span className="min-w-0 flex-1">
          <span className="block font-medium break-words">{a.title}</span>
          <span className="block text-[13px] text-muted-foreground">
            {who}
            {a.yes ? " · asks for a yes first" : ""}
          </span>
        </span>
        <ChevronRight className="size-4 shrink-0 text-muted-foreground rtl:rotate-180" aria-hidden />
      </button>
    </li>
  );
}

export const linksFrom = (kind: string, to: string): Open | null => {
  if (isOwn(kind)) return { at: "link", kind, to };
  return isOwn(to) ? { at: "link", kind: to, to: kind } : null;
};
