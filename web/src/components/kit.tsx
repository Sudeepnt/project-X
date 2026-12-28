/** Building blocks every hub shares, so forty screens read as one product. */

import type { UseQueryResult } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { createContext, type FormEvent, type ReactNode, useContext, useEffect, useState } from "react";
import { cn } from "@/lib/cn";
import { fromMinor, toMinor } from "@/lib/format";
import { LoadError, Loading } from "@/pages/system";
import {
  Button,
  Card,
  CardHeader,
  Count,
  EmptyState,
  Input,
  PageHeader,
  Sheet,
  tabLine,
  tabWord,
  tabWordOn,
} from "./ui";

/* ------------------------------------------------------------------ a hub: one page, a few tabs */

export interface HubTab {
  id: string;
  label: string;
  /** A small number beside the label, for things waiting. */
  count?: number | null;
  render: () => ReactNode;
}

/** Tabs of the open area that this person may not see (their role or department). The shell fills it. */
export const HiddenTabs = createContext<string[]>([]);

/** The open tab lives in the address (?tab=), so links and Back work. */
export function useTab<T extends string>(ids: readonly T[], key = "tab"): [T, (id: T) => void] {
  const search = useSearch({ strict: false }) as Record<string, string | undefined>;
  const navigate = useNavigate();
  const wanted = search[key] as T | undefined;
  const current = wanted && ids.includes(wanted) ? wanted : (ids[0] as T);
  const set = (id: T) =>
    navigate({
      to: ".",
      search: ((prev: Record<string, unknown>) => ({ ...prev, [key]: id })) as never,
      replace: true,
    });
  return [current, set];
}

/** One value kept in the address (?key=), such as the record that is open. Empty clears it. */
export function useParam(key: string): [string | undefined, (value?: string | null) => void] {
  const search = useSearch({ strict: false }) as Record<string, string | undefined>;
  const navigate = useNavigate();
  const set = (value?: string | null) =>
    navigate({
      to: ".",
      search: ((prev: Record<string, unknown>) => {
        const next = { ...prev };
        if (value) next[key] = value;
        else delete next[key];
        return next;
      }) as never,
      replace: true,
    });
  return [search[key] || undefined, set];
}

export function HubPage({
  title,
  subtitle,
  actions,
  tabs: all,
  children,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  tabs: HubTab[];
  /** Shown above the tabs on every tab (a short summary row, a notice). */
  children?: ReactNode;
}) {
  const hidden = useContext(HiddenTabs);
  const tabs = hidden.length ? all.filter((t) => !hidden.includes(t.id)) : all;
  const [tab, setTab] = useTab(tabs.map((t) => t.id));
  const open = tabs.find((t) => t.id === tab) ?? tabs[0];
  const intoView = (el: HTMLButtonElement | null) => el?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  return (
    <div>
      <PageHeader title={title} subtitle={subtitle} actions={actions} />
      {children}
      {tabs.length > 1 ? (
        <div role="tablist" aria-label="Sections" className={tabLine}>
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              id={`tab-${t.id}`}
              aria-selected={t.id === tab}
              ref={t.id === tab ? intoView : undefined}
              onClick={() => setTab(t.id)}
              className={cn(tabWord, t.id === tab && tabWordOn)}
            >
              {t.label}
              {t.count ? <Count className="-me-0.5 bg-muted">{t.count}</Count> : null}
            </button>
          ))}
        </div>
      ) : null}
      <div role="tabpanel" aria-labelledby={open ? `tab-${open.id}` : undefined}>
        {open?.render()}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ loading, then the data */

/** Shows the loading rows, then a way to try again, then the data. */
export function Loaded<T>({
  query,
  rows,
  children,
}: {
  query: UseQueryResult<T>;
  rows?: number;
  children: (data: T) => ReactNode;
}) {
  // What is already on screen stays there when a quiet re-read fails (a server restart, a dropped connection).
  if (query.data !== undefined) return <>{children(query.data)}</>;
  if (query.error) return <LoadError error={query.error} retry={() => query.refetch()} />;
  return <Loading rows={rows} />;
}

/** The same for a list read with `useList`: loading rows, then a way to try again, then the rows. */
export function LoadedList<T>({
  list,
  rows,
  children,
}: {
  list: { rows: T[] | undefined; error: unknown; refetch: () => unknown };
  rows?: number;
  children: (rows: T[]) => ReactNode;
}) {
  if (list.rows !== undefined) return <>{children(list.rows)}</>;
  if (list.error) return <LoadError error={list.error} retry={() => list.refetch()} />;
  return <Loading rows={rows} />;
}

/* ------------------------------------------------------------------ numbers at a glance */

export function Stats({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4", className)}>{children}</div>;
}

/** One number on a card: its name, the number, and in small what it means or how it moved. */
export function Stat({
  label,
  value,
  hint,
  tone,
  icon,
  delta,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "good" | "warning" | "critical";
  /** A small sign before the name. */
  icon?: ReactNode;
  /** How it moved against the time before: a <Delta>. */
  delta?: ReactNode;
}) {
  return (
    <Card className="px-4 py-3.5">
      <p className="flex min-h-5 items-center gap-1.5 text-[13px] text-muted-foreground [&_svg]:size-[15px]">
        {icon}
        <span className="min-w-0">{label}</span>
      </p>
      <p
        className={cn(
          "mt-1 flex flex-wrap items-center gap-x-2 text-[22px] leading-8 font-semibold tracking-[-0.02em] tabular",
          tone === "good" && "text-success",
          tone === "warning" && "text-warning",
          tone === "critical" && "text-destructive",
        )}
      >
        {value}
        {delta}
      </p>
      {hint ? <p className="mt-0.5 text-[13px] text-muted-foreground">{hint}</p> : null}
    </Card>
  );
}

/* ------------------------------------------------------------------ a card with a heading */

export function Section({
  title,
  subtitle,
  action,
  children,
  className,
  flush,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  /** The content draws its own edges (a table or a list of rows). */
  flush?: boolean;
}) {
  return (
    <Card className={cn("mb-4 overflow-hidden", className)}>
      <CardHeader title={title} subtitle={subtitle} action={action} className="flex-wrap" />
      <div className={flush ? undefined : "px-4 pb-4 sm:px-5 sm:pb-5"}>{children}</div>
    </Card>
  );
}

/* ------------------------------------------------------------------ a list of records */

export interface Column<T> {
  header: string;
  cell: (row: T) => ReactNode;
  align?: "right";
  /** Left out on a phone, where each record is a small card. */
  wide?: boolean;
  className?: string;
}

/** Holds the buttons of a record. It takes no room when there are none. */
function Under({ className, children }: { className: string; children: ReactNode }) {
  if (!children) return null;
  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: only keeps a press on a button here from opening the record
    // biome-ignore lint/a11y/useKeyWithClickEvents: the buttons inside answer to the keyboard themselves
    <div onClick={(e) => e.stopPropagation()} className={cn("max-w-full [&:not(:empty)]:pt-1.5", className)}>
      {children}
    </div>
  );
}

/** A table on a laptop; on a phone each record becomes a stacked card, first column as its title. */
export function DataTable<T>({
  rows,
  columns,
  rowKey,
  onRowClick,
  under,
  empty,
  label,
  hasMore,
  onMore,
  loadingMore,
}: {
  rows: T[];
  columns: Column<T>[];
  rowKey: (row: T) => string;
  onRowClick?: (row: T) => void;
  /** Buttons that belong to a record, under its name: pressing one doesn't open the record. */
  under?: (row: T) => ReactNode;
  /** What to show when there is nothing: normally an <EmptyState>. */
  empty?: ReactNode;
  /** What the table lists, for screen readers. */
  label: string;
  /** From useList: there is more than is shown, and how to get it. */
  hasMore?: boolean;
  onMore?: () => void;
  loadingMore?: boolean;
}) {
  if (!rows.length) return <>{empty ?? <EmptyState title="Nothing here yet" />}</>;
  const [first, ...rest] = columns;
  const more =
    hasMore && onMore ? (
      <div className="border-t border-border px-5 py-2.5 text-center">
        <Button variant="ghost" size="sm" loading={loadingMore} onClick={onMore}>
          Show more
        </Button>
      </div>
    ) : null;
  return (
    <>
      <div className="hidden overflow-x-auto border-t border-border sm:block">
        <table className="w-full text-sm" aria-label={label}>
          <thead>
            <tr className="bg-muted/60 text-start text-[12.5px] text-muted-foreground">
              {columns.map((c) => (
                <th
                  key={c.header}
                  scope="col"
                  className={cn(
                    "h-9 px-4 font-medium whitespace-nowrap first:ps-5 last:pe-5",
                    c.align === "right" ? "text-end" : "text-start",
                  )}
                >
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border border-t border-border">
            {rows.map((row) => (
              <tr
                key={rowKey(row)}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                onKeyDown={
                  onRowClick
                    ? (e) => {
                        if (e.key === "Enter" && e.target === e.currentTarget) onRowClick(row);
                      }
                    : undefined
                }
                tabIndex={onRowClick ? 0 : undefined}
                className={cn(
                  onRowClick &&
                    "cursor-pointer transition-colors hover:bg-muted/60 focus-visible:bg-muted focus-visible:outline-none",
                )}
              >
                {columns.map((c, i) => (
                  <td
                    key={c.header}
                    className={cn(
                      "h-12 px-4 py-2 align-middle first:ps-5 last:pe-5",
                      c.align === "right" && "text-end tabular",
                      c.className,
                    )}
                  >
                    {c.cell(row)}
                    {under && i === 0 ? <Under className="w-[19rem]">{under(row)}</Under> : null}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="divide-y divide-border border-t border-border sm:hidden" aria-label={label}>
        {rows.map((row) => {
          const body = (
            <>
              <span className="block text-sm font-medium">{first?.cell(row)}</span>
              <span className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-foreground/80">
                {rest
                  .filter((c) => !c.wide)
                  .map((c) => (
                    <span key={c.header}>
                      {c.header ? <span className="text-muted-foreground">{c.header}: </span> : null}
                      {c.cell(row)}
                    </span>
                  ))}
              </span>
            </>
          );
          return (
            <li key={rowKey(row)}>
              {onRowClick ? (
                <button
                  type="button"
                  onClick={() => onRowClick(row)}
                  className="block w-full px-4 py-3 text-start hover:bg-muted"
                >
                  {body}
                </button>
              ) : (
                <div className="px-4 py-3">{body}</div>
              )}
              {under ? <Under className="-mt-1 px-4 pb-3">{under(row)}</Under> : null}
            </li>
          );
        })}
      </ul>
      {more}
    </>
  );
}

/** Label on the left, value on the right; for the facts about one record. */
export function Facts({ rows }: { rows: [label: string, value: ReactNode][] }) {
  return (
    <dl className="divide-y divide-border text-sm">
      {rows
        .filter(([, v]) => v !== null && v !== undefined && v !== "")
        .map(([label, value]) => (
          <div key={label} className="flex items-baseline justify-between gap-4 py-2">
            <dt className="shrink-0 text-muted-foreground">{label}</dt>
            <dd className="min-w-0 text-end break-words">{value}</dd>
          </div>
        ))}
    </dl>
  );
}

/* ------------------------------------------------------------------ forms */

/** A form in a side sheet: fields, then one button. Enter submits; the button waits while saving. */
export function FormSheet({
  open,
  onClose,
  title,
  subtitle,
  submit,
  pending,
  disabled,
  onSubmit,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  subtitle?: ReactNode;
  /** The button's words: say what happens ("Send invoice"), not "Submit". */
  submit: string;
  pending?: boolean;
  disabled?: boolean;
  onSubmit: () => void;
  children: ReactNode;
}) {
  const go = (e: FormEvent) => {
    e.preventDefault();
    if (!disabled && !pending) onSubmit();
  };
  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()} title={title} subtitle={subtitle}>
      <form onSubmit={go} className="space-y-4">
        {children}
        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={pending} disabled={disabled}>
            {submit}
          </Button>
        </div>
      </form>
    </Sheet>
  );
}

export { fromMinor, toMinor };

/** An amount of money typed the way people write it; gives the server's smallest unit. */
export function MoneyInput({
  id,
  value,
  onChange,
  currency,
  required,
  placeholder,
}: {
  id?: string;
  value: number | null;
  onChange: (minor: number | null) => void;
  currency: string;
  required?: boolean;
  placeholder?: string;
}) {
  const [text, setText] = useState(fromMinor(value, currency));
  // Follow a value set from outside (a form reset, a record loaded), but not our own typing.
  useEffect(() => {
    setText((t) => (toMinor(t, currency) === value ? t : fromMinor(value, currency)));
  }, [value, currency]);
  return (
    <div className="relative">
      <span className="pointer-events-none absolute top-1/2 start-3 -translate-y-1/2 text-[13px] text-muted-foreground">
        {currency}
      </span>
      <Input
        id={id}
        inputMode="decimal"
        required={required}
        placeholder={placeholder ?? "0"}
        className="ps-12 tabular"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          onChange(toMinor(e.target.value, currency));
        }}
      />
    </div>
  );
}
