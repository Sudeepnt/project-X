/**
 * The side panel both faces share: the client's and our employees'. A sheet of paper lying on the canvas, with a
 * wordmark, one main button, rows with counts, a tree for the open area, and the person at the foot. It can be folded
 * to a rail of icons (kept in this browser). Every measure is here, so the two never drift apart: see docs/DESIGN.md.
 */
import * as Dialog from "@radix-ui/react-dialog";
import { PanelLeft, X } from "lucide-react";
import { createContext, type ReactNode, useCallback, useContext, useSyncExternalStore } from "react";
import { Count, Kbd, Tip } from "@/components/ui";
import { cn } from "@/lib/cn";
import { Link } from "@/lib/nav";

/* ------------------------------------------------------------------ folded or open */

const listeners = new Set<() => void>();
const keep = (map: boolean) => (map ? "px-panel-map" : "px-panel");
const read = (map: boolean) => {
  try {
    const said = localStorage.getItem(keep(map));
    return said ? said === "folded" : map;
  } catch {
    return map;
  }
};
/** Kept per kind of page: beside a map the panel starts folded, because the map needs the room. */
export function useFolded(map = false): [boolean, (v: boolean) => void] {
  const folded = useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => read(map),
  );
  const set = useCallback(
    (v: boolean) => {
      try {
        localStorage.setItem(keep(map), v ? "folded" : "open");
      } catch {
        // A browser that refuses storage keeps the usual width.
      }
      for (const l of listeners) l();
    },
    [map],
  );
  return [folded, set];
}

/** Inside a folded panel only icons show; their words stay for screen readers and in the tip. */
const Folded = createContext(false);
export const useIsFolded = () => useContext(Folded);

/** Leaves room for the panel beside the page. */
export const besidePanel = (folded: boolean) => (folded ? "lg:ps-[88px]" : "lg:ps-[300px]");

/* ------------------------------------------------------------------ the panel */

export function SidePanel({
  label,
  head,
  children,
  card,
  foot,
  folded,
  onFold,
}: {
  /** One live number, above the person. */
  card?: ReactNode;
  folded: boolean;
  onFold: (v: boolean) => void;
  label: string;
  head: ReactNode;
  children: ReactNode;
  foot: ReactNode;
}) {
  return (
    <aside
      className={cn(
        "fixed inset-y-3 start-3 z-30 hidden overflow-hidden rounded-[22px] bg-panel shadow-[var(--shadow-sm)] ring-1 ring-hairline transition-[width] duration-200 lg:block",
        folded ? "w-[68px]" : "w-[280px]",
      )}
    >
      <Folded.Provider value={folded}>
        <PanelBody
          label={label}
          head={head}
          card={card}
          foot={foot}
          fold={
            <IconButton label={folded ? "Open the menu" : "Fold the menu"} onClick={() => onFold(!folded)}>
              <PanelLeft className="size-[18px]" aria-hidden />
            </IconButton>
          }
        >
          {children}
        </PanelBody>
      </Folded.Provider>
    </aside>
  );
}

function PanelBody({
  label,
  head,
  children,
  card,
  foot,
  fold,
}: {
  card?: ReactNode;
  label: string;
  head: ReactNode;
  children: ReactNode;
  foot: ReactNode;
  fold: ReactNode;
}) {
  const folded = useIsFolded();
  return (
    <div className={cn("flex h-full flex-col", folded ? "items-center px-2 py-3.5" : "px-3 py-3.5")}>
      <div className={cn("flex shrink-0 items-center", folded ? "flex-col gap-2" : "gap-0.5")}>
        <div className={cn("min-w-0", folded ? "" : "flex-1")}>{head}</div>
        {fold}
      </div>
      <nav
        aria-label={label}
        className={cn(
          "min-h-0 flex-1 overflow-y-auto overscroll-contain py-3 [scrollbar-width:thin]",
          folded ? "w-full" : "-mx-1 px-1",
        )}
      >
        {children}
      </nav>
      {folded ? null : card}
      <div
        className={cn("w-full shrink-0 border-t border-hairline pt-3", folded && "flex flex-col items-center gap-1.5")}
      >
        {foot}
      </div>
    </div>
  );
}

/** The same panel on a phone, where it slides in from the side. */
export function SideDrawer({
  open,
  onOpenChange,
  label,
  head,
  children,
  foot,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  label: string;
  head: ReactNode;
  children: ReactNode;
  foot: ReactNode;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 animate-in bg-[rgb(28_27_22/0.38)] lg:hidden" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed inset-y-2 start-2 z-50 w-[min(300px,calc(100vw-48px))] animate-in overflow-hidden rounded-[22px] bg-panel shadow-[var(--shadow-lg)] ring-1 ring-hairline lg:hidden"
        >
          <Dialog.Title className="sr-only">{label}</Dialog.Title>
          <PanelBody
            label={label}
            head={head}
            foot={foot}
            fold={
              <Dialog.Close asChild>
                <IconButton label="Close the menu">
                  <X className="size-[18px]" aria-hidden />
                </IconButton>
              </Dialog.Close>
            }
          >
            {children}
          </PanelBody>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/* ------------------------------------------------------------------ what goes in it */

/** The square with a letter or a sign that stands for a business, and for us. */
export function Mark({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "flex size-9 shrink-0 items-center justify-center rounded-[11px] bg-accent-fill font-display text-[19px] leading-none font-semibold text-on-accent",
        className,
      )}
    >
      {children}
    </span>
  );
}

/** A name set like a nameplate, with one quiet line under it. */
export function Wordmark({
  name,
  note,
  small,
  line,
}: {
  name: string;
  note?: ReactNode;
  small?: boolean;
  /** Only one line fits (the bar of a phone). */
  line?: boolean;
}) {
  return (
    <span className="block min-w-0 flex-1">
      <span
        className={cn(
          "font-display leading-[1.12] font-semibold tracking-[-0.018em] [overflow-wrap:anywhere]",
          line ? "line-clamp-1" : "line-clamp-2",
          small ? "text-[16.5px]" : "text-[19px]",
        )}
      >
        {name}
      </span>
      {note ? <span className="block truncate text-[12.5px] leading-snug text-muted">{note}</span> : null}
    </span>
  );
}

export function IconButton({
  label,
  framed,
  className,
  children,
  ...props
}: React.ComponentProps<"button"> & { label: string; framed?: boolean }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={cn(
        "relative flex size-9 shrink-0 items-center justify-center rounded-control text-text-2 transition-colors hover:bg-fill-2 hover:text-text pointer-coarse:size-11",
        framed && "bg-elevated ring-1 ring-hairline ring-inset shadow-[var(--shadow-sm)]",
        className,
      )}
      {...props}
    >
      {children}
    </button>
  );
}

/** The one main button of a panel. */
export function MainAction({
  icon,
  label,
  keys,
  count,
  busy,
  onClick,
}: {
  icon: ReactNode;
  label: string;
  /** The keys that do the same. */
  keys?: string;
  /** How many wait behind it. */
  count?: string;
  busy?: boolean;
  onClick: () => void;
}) {
  const folded = useIsFolded();
  const button = (
    <button
      type="button"
      onClick={onClick}
      disabled={busy}
      aria-label={folded ? label : undefined}
      className={cn(
        "mb-3 flex h-11 items-center rounded-[13px] bg-accent-fill text-[14.5px] font-medium text-on-accent shadow-[0_1px_2px_rgb(0_0_0/0.16)] transition-[background] hover:bg-[color-mix(in_srgb,var(--accent-fill)_86%,var(--bg))]",
        folded ? "mx-auto w-11 justify-center" : "w-full gap-3 px-3.5",
      )}
    >
      {icon}
      {folded ? null : (
        <>
          <span className="flex-1 text-start">{label}</span>
          {keys ? (
            <span aria-hidden className="font-mono text-[12px] opacity-65">
              {keys}
            </span>
          ) : null}
          {count ? <span className="font-mono text-[13px] tabular opacity-75">{count}</span> : null}
        </>
      )}
    </button>
  );
  return folded ? (
    <Tip content={label} side="right">
      {button}
    </Tip>
  ) : (
    button
  );
}

/** Looks like a field, opens the search. */
export function SearchField({ onClick, label, keys }: { onClick: () => void; label: string; keys: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex h-10 min-w-0 flex-1 items-center gap-2.5 rounded-control bg-elevated ps-3 pe-2 text-[14px] text-muted shadow-[var(--shadow-sm)] ring-1 ring-hairline ring-inset transition-colors hover:text-text"
    >
      <SearchSign />
      <span className="flex-1 text-start">{label}</span>
      <Kbd>{keys}</Kbd>
    </button>
  );
}
const SearchSign = () => (
  <svg viewBox="0 0 24 24" className="lucide size-[17px]" fill="none" stroke="currentColor" aria-hidden="true">
    <circle cx="11" cy="11" r="7.5" />
    <path d="m20.5 20.5-4-4" strokeLinecap="round" />
  </svg>
);

/** One row of the menu. Give it an address or something to do. */
export function SideRow({
  icon: Icon,
  label,
  to,
  onClick,
  active,
  count,
  strong,
}: {
  icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
  label: string;
  to?: string;
  onClick?: () => void;
  active?: boolean;
  count?: string | null;
  /** The count waits for this person: it gets a chip. */
  strong?: boolean;
}) {
  const folded = useIsFolded();
  const look = cn(
    "flex items-center rounded-control text-[14.5px] font-medium transition-colors pointer-coarse:h-11",
    folded ? "relative mx-auto size-10 justify-center" : "h-10 w-full gap-3 px-3 text-start",
    active ? "bg-accent-soft text-text" : "text-text-2 hover:bg-fill-2 hover:text-text",
  );
  const inside = (
    <>
      <Icon className={cn("size-[19px] shrink-0", active ? "text-text" : "text-muted")} aria-hidden />
      <span className={folded ? "sr-only" : "min-w-0 flex-1 truncate"}>{label}</span>
      {count && !folded ? (
        <Count strong={strong} className={strong ? undefined : "-me-1"}>
          {count}
        </Count>
      ) : null}
      {count && folded ? (
        <>
          <span className="sr-only">{count}</span>
          {strong ? (
            <span aria-hidden className="absolute end-1.5 top-1.5 size-2 rounded-full bg-critical-fill" />
          ) : null}
        </>
      ) : null}
    </>
  );
  const row = to ? (
    <Link to={to as string} aria-current={active ? "page" : undefined} className={look}>
      {inside}
    </Link>
  ) : (
    <button type="button" onClick={onClick} className={look}>
      {inside}
    </button>
  );
  return folded ? (
    <Tip content={count ? `${label}: ${count}` : label} side="right">
      {row}
    </Tip>
  ) : (
    row
  );
}

/** The small label over a group, with at most one thing to do. */
export function SideLabel({ children, action }: { children: ReactNode; action?: ReactNode }) {
  if (useIsFolded()) return <div aria-hidden className="mx-auto my-3 h-px w-6 bg-hairline-strong" />;
  return (
    <div className="mt-5 mb-1 flex min-h-8 items-center justify-between ps-3 pe-0.5">
      <span className="caps text-muted">{children}</span>
      {action}
    </div>
  );
}

/** The parts of the open area, hanging from it. */
export function SideTree({ items }: { items: { key: string; label: string; to: string; active: boolean }[] }) {
  if (useIsFolded() || items.length < 2) return null;
  return (
    <ul className="ms-[21px] mb-1 pt-0.5">
      {items.map((t, i) => (
        <li key={t.key} className="relative ps-4">
          <span
            aria-hidden
            className="absolute start-0 top-0 h-[17px] w-3 rounded-es-[8px] border-s border-b border-hairline-strong"
          />
          {i < items.length - 1 ? (
            <span aria-hidden className="absolute start-0 top-0 h-full border-s border-hairline-strong" />
          ) : null}
          <Link
            to={t.to as string}
            aria-current={t.active ? "true" : undefined}
            className={cn(
              "flex h-[34px] items-center rounded-[9px] px-2.5 text-[13.5px] transition-colors",
              t.active ? "font-medium text-text" : "text-muted hover:bg-fill-2 hover:text-text",
            )}
          >
            <span className="truncate">{t.label}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** A small live card in the panel: one number that matters now. On a low screen the menu needs the room. */
export function SideCard({
  to,
  label,
  long,
  children,
}: {
  to: string;
  label: string;
  /** The menu above it is long. */
  long?: boolean;
  children: ReactNode;
}) {
  return (
    <Link
      to={to as string}
      aria-label={label}
      className={cn(
        "mt-2 mb-3 block shrink-0 rounded-[15px] bg-surface p-3.5 shadow-[var(--shadow-sm)] ring-1 ring-hairline transition-shadow hover:shadow-[var(--shadow-md)]",
        long ? "[@media(max-height:940px)]:hidden" : "[@media(max-height:680px)]:hidden",
      )}
    >
      {children}
    </Link>
  );
}

/** A person as a small round with their first letter, on one of a few quiet papers. */
const PAPERS = ["#dfe6d8", "#eadfcb", "#d9e2ea", "#ecdad3", "#e2dcea"];
export function Avatar({ name, size = 36 }: { name?: string | null; size?: number }) {
  const n = [...(name ?? "")].reduce((a, c) => a + (c.codePointAt(0) ?? 0), 0);
  return (
    <span
      aria-hidden
      className="flex shrink-0 items-center justify-center rounded-full font-display font-semibold text-[#2b2a25]"
      style={{ width: size, height: size, fontSize: size * 0.46, background: PAPERS[n % PAPERS.length] }}
    >
      {name?.trim().slice(0, 1).toUpperCase() || "·"}
    </span>
  );
}
