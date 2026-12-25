/** Building blocks every hub shares, so forty screens read as one product. */

import type { UseQueryResult } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { cn } from "@/lib/cn";
import { LoadError, Loading } from "@/pages/system";
import { Button, Card, CardHeader, EmptyState, Input, PageHeader, Sheet } from "./ui";

/* ------------------------------------------------------------------ a hub: one page, a few tabs */

export interface HubTab {
  id: string;
  label: string;
  /** A small number beside the label, for things waiting. */
  count?: number | null;
  render: () => ReactNode;
}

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
  tabs,
  children,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  tabs: HubTab[];
  /** Shown above the tabs on every tab (a short summary row, a notice). */
  children?: ReactNode;
}) {
  const [tab, setTab] = useTab(tabs.map((t) => t.id));
  const open = tabs.find((t) => t.id === tab) ?? tabs[0];
  const intoView = (el: HTMLButtonElement | null) => el?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  return (
    <div>
      <PageHeader title={title} subtitle={subtitle} actions={actions} />
      {children}
      {tabs.length > 1 ? (
        <div
          role="tablist"
          aria-label="Sections"
          className="-mx-1 mb-5 flex gap-1 overflow-x-auto px-1 pb-1 [scrollbar-width:none]"
        >
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              id={`tab-${t.id}`}
              aria-selected={t.id === tab}
              ref={t.id === tab ? intoView : undefined}
              onClick={() => setTab(t.id)}
              className={cn(
                "rounded-full px-3.5 py-1.5 text-[14px] font-medium whitespace-nowrap transition-colors",
                t.id === tab ? "bg-accent-soft text-accent" : "text-text-2 hover:bg-fill-2",
              )}
            >
              {t.label}
              {t.count ? (
                <span className="ms-1.5 rounded-full bg-[var(--critical-soft)] px-1.5 py-0.5 text-[11.5px] text-critical tabular">
                  {t.count}
                </span>
              ) : null}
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

export function Stat({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "good" | "warning" | "critical";
}) {
  return (
    <Card className="p-4">
      <p className="text-[13px] text-muted">{label}</p>
      <p
        className={cn(
          "mt-1 text-[22px] font-semibold tracking-[-0.02em] tabular",
          tone === "good" && "text-good",
          tone === "warning" && "text-warning",
          tone === "critical" && "text-critical",
        )}
      >
        {value}
      </p>
      {hint ? <p className="mt-0.5 text-[12.5px] text-muted">{hint}</p> : null}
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
    <Card className={cn("mb-5 overflow-hidden", className)}>
      <CardHeader title={title} subtitle={subtitle} action={action} className="flex-wrap" />
      <div className={flush ? undefined : "px-5 pb-5"}>{children}</div>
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

/** A table on a laptop; on a phone each record becomes a stacked card, first column as its title. */
export function DataTable<T>({
  rows,
  columns,
  rowKey,
  onRowClick,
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
      <div className="border-t border-hairline px-5 py-3 text-center">
        <Button variant="ghost" size="sm" loading={loadingMore} onClick={onMore}>
          Show more
        </Button>
      </div>
    ) : null;
  return (
    <>
      <div className="hidden overflow-x-auto sm:block">
        <table className="w-full text-[14px]" aria-label={label}>
          <thead>
            <tr className="text-start text-[12.5px] text-muted">
              {columns.map((c) => (
                <th
                  key={c.header}
                  scope="col"
                  className={cn("px-5 py-2 font-medium", c.align === "right" ? "text-end" : "text-start")}
                >
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-hairline border-t border-hairline">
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
                  onRowClick && "cursor-pointer hover:bg-fill-2 focus-visible:bg-fill-2 focus-visible:outline-none",
                )}
              >
                {columns.map((c) => (
                  <td
                    key={c.header}
                    className={cn("px-5 py-3 align-middle", c.align === "right" && "text-end tabular", c.className)}
                  >
                    {c.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="divide-y divide-hairline border-t border-hairline sm:hidden" aria-label={label}>
        {rows.map((row) => {
          const body = (
            <>
              <span className="block text-[15px] font-medium">{first?.cell(row)}</span>
              <span className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-text-2">
                {rest
                  .filter((c) => !c.wide)
                  .map((c) => (
                    <span key={c.header}>
                      {c.header ? <span className="text-muted">{c.header}: </span> : null}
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
                  className="block w-full px-5 py-3 text-start hover:bg-fill-2"
                >
                  {body}
                </button>
              ) : (
                <div className="px-5 py-3">{body}</div>
              )}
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
    <dl className="divide-y divide-hairline text-[14px]">
      {rows
        .filter(([, v]) => v !== null && v !== undefined && v !== "")
        .map(([label, value]) => (
          <div key={label} className="flex items-baseline justify-between gap-4 py-2">
            <dt className="shrink-0 text-muted">{label}</dt>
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

const DECIMALS: Record<string, number> = { JPY: 0, KRW: 0, VND: 0, BHD: 3, KWD: 3, OMR: 3, JOD: 3 };
/** "1,250.50" typed by a person into the smallest unit the server keeps (paise, cents). Null when it isn't a number. */
export function toMinor(text: string, currency = "USD"): number | null {
  const clean = text.replace(/[,\s]/g, "");
  if (!clean || !/^\d*\.?\d*$/.test(clean)) return null;
  const n = Number(clean);
  return Number.isFinite(n) ? Math.round(n * 10 ** (DECIMALS[currency] ?? 2)) : null;
}
export function fromMinor(minor: number | null | undefined, currency = "USD"): string {
  if (minor == null) return "";
  const exp = DECIMALS[currency] ?? 2;
  const value = minor / 10 ** exp;
  return value % 1 === 0 ? String(value) : value.toFixed(exp);
}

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
      <span className="pointer-events-none absolute top-1/2 start-3 -translate-y-1/2 text-[13px] text-muted">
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
