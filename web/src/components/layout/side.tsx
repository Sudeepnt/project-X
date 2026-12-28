/**
 * The frame both faces share, as Panelo draws it: the menu lies on the grey ground, the page is a sheet raised beside
 * it, and the open row of the menu is a white key. The menu folds to a rail of icons (kept in this browser). Every
 * measure is here, so the client's side and the desk never drift apart: see docs/DESIGN.md.
 */
import { PanelLeft, X } from "lucide-react";
import { createContext, type ReactNode, useCallback, useContext, useSyncExternalStore } from "react";
import { Sheet, SheetClose, SheetContent, SheetTitle } from "@/components/panelo/ui/sheet";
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
export const besidePanel = (folded: boolean) => (folded ? "lg:ps-[60px]" : "lg:ps-[256px]");

/**
 * The edge of the sheet the page lies on. It stays still while the page scrolls under it: the grey around it is this
 * element's own shadow, so the window keeps its one scrollbar and Back returns to where the person was.
 */
export function PageSheet({ folded }: { folded: boolean }) {
  return (
    <div
      aria-hidden
      className={cn(
        "pointer-events-none fixed inset-y-2 end-2 z-20 hidden rounded-2xl shadow-[0_0_0_80px_var(--sidebar),0_1px_3px_rgb(0_0_0/0.06)] ring-1 ring-border transition-[inset-inline-start] duration-200 [clip-path:inset(-8px)] lg:block",
        folded ? "start-[60px]" : "start-[256px]",
      )}
    />
  );
}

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
        "fixed inset-y-0 start-0 z-30 hidden overflow-hidden bg-sidebar transition-[width] duration-200 lg:block",
        folded ? "w-[60px]" : "w-[256px]",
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
              <PanelLeft className="size-4" aria-hidden />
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
    <div className={cn("flex h-full flex-col", folded ? "items-center px-2 py-3" : "px-2.5 py-3")}>
      <div className={cn("flex shrink-0 items-center", folded ? "flex-col gap-2" : "gap-0.5")}>
        <div className={cn("min-w-0", folded ? "" : "flex-1")}>{head}</div>
        {fold}
      </div>
      <nav
        aria-label={label}
        className={cn(
          "min-h-0 flex-1 overflow-y-auto overscroll-contain py-2.5 [mask-image:linear-gradient(to_bottom,transparent,black_10px,black_calc(100%-20px),transparent)] [scrollbar-width:none]",
          folded ? "w-full" : "-mx-1 px-1",
        )}
      >
        {children}
      </nav>
      {folded ? null : card}
      <div className={cn("w-full shrink-0 pt-1", folded && "flex flex-col items-center gap-1.5")}>{foot}</div>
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
    <Sheet side="left" open={open} onOpenChange={(o) => onOpenChange(o)}>
      <SheetContent
        overlayClassName="bg-black/25 lg:hidden dark:bg-black/50"
        className="w-[min(280px,calc(100vw-48px))] overflow-hidden bg-sidebar lg:hidden"
      >
        <SheetTitle className="sr-only">{label}</SheetTitle>
        <PanelBody
          label={label}
          head={head}
          foot={foot}
          fold={
            <SheetClose render={<IconButton label="Close the menu" />}>
              <X className="size-4" aria-hidden />
            </SheetClose>
          }
        >
          {children}
        </PanelBody>
      </SheetContent>
    </Sheet>
  );
}

/* ------------------------------------------------------------------ what goes in it */

/** The square with a letter or a sign that stands for a business, and for us. */
export function Mark({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-[15px] leading-none font-semibold text-primary-foreground",
        className,
      )}
    >
      {children}
    </span>
  );
}

/** A name, with one quiet line under it. */
export function Wordmark({
  name,
  note,
  line,
}: {
  name: string;
  note?: ReactNode;
  /** Only one line fits (the bar of a phone). */
  line?: boolean;
}) {
  return (
    <span className="block min-w-0 flex-1">
      <span
        className={cn(
          "text-sm leading-[18px] font-semibold tracking-[-0.01em] [overflow-wrap:anywhere]",
          line || note ? "line-clamp-1" : "line-clamp-2",
        )}
      >
        {name}
      </span>
      {note ? <span className="block truncate text-xs leading-4 text-muted-foreground">{note}</span> : null}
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
        "relative flex size-8 shrink-0 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground data-open:bg-muted pointer-coarse:size-11",
        framed && "bg-card text-foreground/80 shadow-xs ring-1 ring-border",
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
        "mb-3 flex h-9 items-center rounded-lg bg-primary text-sm font-medium text-primary-foreground shadow-xs transition-[background-color,scale] hover:bg-primary/85 active:scale-[0.98] pointer-coarse:h-11",
        folded ? "mx-auto w-9 justify-center" : "w-full gap-2.5 px-2.5",
      )}
    >
      {icon}
      {folded ? null : (
        <>
          <span className="flex-1 text-start">{label}</span>
          {keys ? (
            <span aria-hidden className="text-xs opacity-65">
              {keys}
            </span>
          ) : null}
          {count ? <span className="text-[13px] tabular opacity-75">{count}</span> : null}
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
      className="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-lg bg-card ps-2.5 pe-1.5 text-[13px] text-muted-foreground shadow-xs ring-1 ring-border transition-colors hover:text-foreground"
    >
      <SearchSign />
      <span className="flex-1 text-start">{label}</span>
      <Kbd>{keys}</Kbd>
    </button>
  );
}
const SearchSign = () => (
  <svg viewBox="0 0 24 24" className="lucide size-4" fill="none" stroke="currentColor" aria-hidden="true">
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
  alive,
}: {
  icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
  label: string;
  to?: string;
  onClick?: () => void;
  active?: boolean;
  count?: string | null;
  /** The count waits for this person: it gets a chip. */
  strong?: boolean;
  /** Something runs behind it this very moment: a small beating dot, and in words what it is. */
  alive?: string | null;
}) {
  const folded = useIsFolded();
  const look = cn(
    "flex items-center rounded-lg text-sm transition-colors pointer-coarse:h-11",
    folded ? "relative mx-auto size-9 justify-center" : "h-[34px] w-full gap-2.5 px-2.5 text-start",
    active
      ? "bg-card font-medium text-foreground shadow-xs ring-1 ring-border"
      : "text-foreground/80 hover:bg-muted hover:text-foreground",
  );
  const inside = (
    <>
      <Icon className={cn("size-[17px] shrink-0", active ? "text-foreground" : "text-muted-foreground")} aria-hidden />
      <span className={folded ? "sr-only" : "min-w-0 flex-1 truncate"}>{label}</span>
      {count && !folded ? (
        <Count strong={strong} className={strong ? "h-[18px] rounded-full" : "-me-1"}>
          {count}
        </Count>
      ) : null}
      {alive ? (
        <span className={cn("inline-flex items-center gap-1.5", folded && "absolute end-1.5 top-1.5")}>
          <span aria-hidden className="relative flex size-2">
            <span className="absolute inset-0 rounded-full bg-success-solid opacity-60 motion-safe:animate-ping" />
            <span className="relative size-2 rounded-full bg-success-solid" />
          </span>
          <span className={folded ? "sr-only" : "text-xs text-success tabular"}>{alive}</span>
        </span>
      ) : null}
      {count && folded ? (
        <>
          <span className="sr-only">{count}</span>
          {strong ? (
            <span aria-hidden className="absolute end-1.5 top-1.5 size-2 rounded-full bg-destructive-solid" />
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
  if (useIsFolded()) return <div aria-hidden className="mx-auto my-2.5 h-px w-5 bg-input" />;
  return (
    <div className="mt-5 mb-1 flex h-6 items-center justify-between ps-2.5 pe-1">
      <span className="text-[12.5px] text-muted-foreground">{children}</span>
      {action}
    </div>
  );
}

/** The parts of the open area, hanging from it. */
export function SideTree({ items }: { items: { key: string; label: string; to: string; active: boolean }[] }) {
  if (useIsFolded() || items.length < 2) return null;
  return (
    <ul className="ms-[18px] mb-1 pt-0.5">
      {items.map((t, i) => (
        <li key={t.key} className="relative ps-3">
          <span
            aria-hidden
            className="absolute start-0 top-0 h-[15px] w-2.5 rounded-es-md border-s border-b border-input"
          />
          {i < items.length - 1 ? (
            <span aria-hidden className="absolute start-0 top-0 h-full border-s border-input" />
          ) : null}
          <Link
            to={t.to as string}
            aria-current={t.active ? "true" : undefined}
            className={cn(
              "flex h-[30px] items-center rounded-lg px-2 text-[13px] transition-colors",
              t.active ? "font-medium text-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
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
        "mt-2 mb-2 block shrink-0 rounded-xl bg-card p-3 shadow-xs ring-1 ring-border transition-shadow hover:shadow-sm",
        long ? "[@media(max-height:940px)]:hidden" : "[@media(max-height:680px)]:hidden",
      )}
    >
      {children}
    </Link>
  );
}
