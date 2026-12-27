/** Choosing a file, saying which of its columns is which, and checking it, before anything is kept. */
import { useState } from "react";
import { Button, Field, Select, Sheet } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { bpath, useAction } from "@/lib/queries";
import { guess, keep, WANTS } from "./columns";
import { parse, readText, write } from "./csv";
import { Checked, importPaths } from "./import-result";
import { Notice } from "./parts";
import type { Import } from "./types";
import { kindWord } from "./words";

const MAX_ROWS = 5000;
const MAX_BYTES = 2_000_000;

export function ImportForm({
  bid,
  kind,
  onClose,
  onDone,
}: {
  bid: string;
  kind: string;
  onClose: () => void;
  onDone: (id: string) => void;
}) {
  const [rows, setRows] = useState<string[][] | null>(null);
  const [name, setName] = useState("");
  const [at, setAt] = useState<Record<string, number>>({});
  const [wrong, setWrong] = useState<string | null>(null);
  const [checked, setChecked] = useState<Import | null>(null);
  const [fixing, setFixing] = useState(false);
  const path = bpath(bid, "/onboarding/import");
  const wants = WANTS[kind] ?? [];

  const choose = async (file: File | undefined) => {
    setWrong(null);
    setRows(null);
    setChecked(null);
    if (!file) return;
    if (/\.(xlsx?|ods|numbers|pdf)$/i.test(file.name))
      return setWrong(
        "This kind of file can't be read. Open it in your spreadsheet program, save it as CSV, and choose that.",
      );
    const table = parse(await readText(file));
    if (table.length < 2)
      return setWrong("There are no lines in this file. The first line should hold the column names.");
    if (table.length - 1 > MAX_ROWS)
      return setWrong(`That is more than ${formatNumber(MAX_ROWS)} lines. Split it into smaller files.`);
    setName(file.name);
    setRows(table);
    setAt(guess(kind, table[0] ?? []));
  };

  const check = useAction(
    async (chase: boolean) => {
      const csv = write(keep(rows ?? [], at));
      if (new Blob([csv]).size > MAX_BYTES) throw new Error("The file is over 2 MB. Split it into smaller files.");
      const next = await api.post<Import>(`${path}/preview`, { kind, csv, chase_open: chase });
      // The check before this one holds a copy of the file; it isn't needed any more.
      if (checked && checked.id !== next.id)
        await api.delete(`${path}/${checked.id}`).catch((e: unknown) => {
          if (!(e instanceof ApiError)) throw e;
        });
      return next;
    },
    {
      invalidate: importPaths(bid),
      onSuccess: (r) => {
        setChecked(r);
        setFixing(false);
      },
    },
  );

  const header = rows?.[0] ?? [];
  const missing = wants.filter((w) => w.required && at[w.key] === undefined);
  const noWay = kind === "contacts" && at.email === undefined && at.phone === undefined;
  const sample = (i: number | undefined) => (i === undefined ? "" : (rows?.slice(1).find((r) => r[i])?.[i] ?? ""));
  return (
    <Sheet
      open
      onOpenChange={(o) => {
        if (o) return;
        onClose();
        if (checked) onDone(checked.id);
      }}
      title={`Bring in ${kindWord(kind).toLowerCase()}`}
      subtitle={name || "A CSV file, with the column names on the first line."}
    >
      {checked && !fixing ? (
        <Checked
          key={checked.id}
          bid={bid}
          i={checked}
          owner
          onGone={onClose}
          onFix={() => setFixing(true)}
          onChase={(on) => check.mutate(on)}
          onCommitted={() => {
            onClose();
            onDone(checked.id);
          }}
        />
      ) : (
        <div className="space-y-5">
          <Field label="File">
            {(id) => (
              <input
                id={id}
                type="file"
                accept=".csv,.tsv,.txt,text/csv"
                className="block w-full rounded-lg border border-border bg-card p-2 text-sm text-foreground/80 file:me-3 file:rounded-md file:border-0 file:bg-accent file:px-3 file:py-1.5 file:text-[13px] file:font-medium file:text-foreground"
                onChange={(e) => {
                  choose(e.target.files?.[0]).catch((x: unknown) => setWrong(errorMessage(x)));
                }}
              />
            )}
          </Field>
          {wrong ? <Notice tone="critical">{wrong}</Notice> : null}
          {rows ? (
            <>
              <div>
                <h3 className="text-sm font-semibold">Which column is which?</h3>
                <p className="mt-1 text-[13px] text-muted-foreground">
                  {rows.length === 2 ? "1 line" : `${formatNumber(rows.length - 1)} lines`} found. Change what was
                  guessed wrong. Columns you leave out are not sent.
                </p>
              </div>
              <ul className="space-y-3">
                {wants.map((w) => (
                  <li key={w.key}>
                    <Field
                      label={w.required ? `${w.label} (needed)` : w.label}
                      hint={sample(at[w.key]) ? `For example: ${sample(at[w.key]).slice(0, 80)}` : undefined}
                    >
                      {(id) => (
                        <Select
                          id={id}
                          value={at[w.key] ?? ""}
                          onChange={(e) => {
                            const next = { ...at };
                            if (e.target.value === "") delete next[w.key];
                            else next[w.key] = Number(e.target.value);
                            setAt(next);
                          }}
                        >
                          <option value="">Not in this file</option>
                          {header.map((h, i) => (
                            // biome-ignore lint/suspicious/noArrayIndexKey: two columns can have the same name
                            <option key={i} value={i}>
                              {h || `Column ${i + 1}`}
                            </option>
                          ))}
                        </Select>
                      )}
                    </Field>
                  </li>
                ))}
              </ul>
              {at.date !== undefined ? (
                <p className="text-[13px] text-muted-foreground">
                  A date like 03/04/2026 is read as the 3rd of April: the day comes first.
                </p>
              ) : null}
              {missing.length || noWay ? (
                <p className="text-[13px] text-destructive">
                  {noWay
                    ? "Choose the column with the email or the phone."
                    : `Still to choose: ${missing.map((w) => w.label.toLowerCase()).join(", ")}.`}
                </p>
              ) : null}
              <Button
                variant="primary"
                disabled={!!missing.length || noWay}
                loading={check.isPending}
                onClick={() => check.mutate(!!checked?.options.chase_open)}
              >
                Check the file
              </Button>
            </>
          ) : null}
        </div>
      )}
    </Sheet>
  );
}
