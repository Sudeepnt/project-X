/** Every date the business is held to, from every department, in one list. */
import { CalendarCheck } from "lucide-react";
import { useState } from "react";
import { Loaded } from "@/components/kit";
import { Badge, Card, EmptyState, Segmented, Select } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatDay, formatMoney } from "@/lib/format";
import { bpath, useApi, useMe } from "@/lib/queries";
import { Go, homeOf, MoreButton, Notice, ThingLink, useWords } from "./parts";
import type { DateItem, Dates } from "./types";
import { dateWord } from "./words";

const PAGE = 40;
const MOST = 2000;
/** Some dates come from a sentence nobody could read: then what kind of date it is says more than the date again. */
const titleOf = (d: DateItem): string => (/^[\d\s./-]*$/.test(d.title) ? dateWord(d.kind) : d.title);
const when = (d: DateItem): string => {
  const n = Math.abs(d.days_left);
  if (d.days_left === 0) return "Today";
  if (d.days_left === 1) return "Tomorrow";
  if (d.overdue) return n === 1 ? "1 day late" : `${n} days late`;
  return `In ${n} days`;
};

export function DatesTab({ bid }: { bid: string }) {
  const [days, setDays] = useState<"7" | "30" | "90" | "365">("30");
  const [department, setDepartment] = useState("");
  const [shown, setShown] = useState(PAGE);
  const q = useApi<Dates>(bpath(bid, `/twin/deadlines?days=${days}&limit=${MOST}`));
  const words = useWords(bid);
  const currency = useMe().data?.businesses.find((b) => b.id === bid)?.currency;
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmented
          size="sm"
          value={days}
          onChange={(d) => {
            setDays(d);
            setShown(PAGE);
          }}
          options={[
            { value: "7", label: "7 days" },
            { value: "30", label: "30 days" },
            { value: "90", label: "3 months" },
            { value: "365", label: "A year" },
          ]}
        />
        <Select
          className="w-auto min-w-44"
          aria-label="Department"
          value={department}
          onChange={(e) => {
            setDepartment(e.target.value);
            setShown(PAGE);
          }}
        >
          <option value="">Every department</option>
          {[...new Set((q.data?.items ?? []).map((i) => i.department))].map((d) => (
            <option key={d} value={d}>
              {words.department(d)}
            </option>
          ))}
        </Select>
      </div>
      <Loaded query={q} rows={8}>
        {(d) => {
          const rows = d.items.filter((i) => !department || i.department === department);
          const late = rows.filter((i) => i.overdue).length;
          if (!rows.length)
            return (
              <EmptyState
                icon={<CalendarCheck className="size-5" />}
                title="No dates to keep"
                body="Bills, invoices, contracts, filings, jobs, meetings and reminders show here."
              />
            );
          return (
            <>
              {late ? (
                <Notice tone="critical">
                  {late === 1 ? "1 of these is already late." : `${late} of these are already late.`}
                </Notice>
              ) : null}
              {d.total > d.items.length ? (
                <Notice>
                  There are {d.total} dates in this time; the first {d.items.length} are here. Pick a shorter time to
                  see them all.
                </Notice>
              ) : null}
              <Card className="overflow-hidden">
                <ul className="divide-y divide-border">
                  {rows.slice(0, shown).map((i) => {
                    const home = homeOf(bid, i.entity.kind, i.entity.id);
                    const onTheMap = words.kind(i.entity.kind);
                    return (
                      <li
                        key={`${i.kind}${i.entity.id}${i.date}`}
                        className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3"
                      >
                        <div className="w-32 shrink-0">
                          <p className="text-sm font-medium">{formatDay(i.date)}</p>
                          <p className={cn("text-[13px]", i.overdue ? "text-destructive" : "text-muted-foreground")}>
                            {when(i)}
                          </p>
                        </div>
                        <div className="min-w-0 flex-1 basis-52">
                          <p className="text-sm break-words">
                            {onTheMap ? (
                              <ThingLink
                                bid={bid}
                                kind={i.entity.kind}
                                id={i.entity.id}
                                className="font-medium hover:underline"
                              >
                                {titleOf(i)}
                              </ThingLink>
                            ) : home ? (
                              <Go to={home.to} className="font-medium hover:underline">
                                {titleOf(i)}
                              </Go>
                            ) : (
                              titleOf(i)
                            )}
                          </p>
                          <p className="text-[13px] text-muted-foreground">
                            {words.department(i.department)}
                            {i.amount_minor ? `, ${formatMoney(i.amount_minor, currency)}` : ""}
                          </p>
                        </div>
                        {titleOf(i) === dateWord(i.kind) ? null : <Badge>{dateWord(i.kind)}</Badge>}
                      </li>
                    );
                  })}
                </ul>
                {rows.length > shown ? <MoreButton onMore={() => setShown(shown + PAGE)} /> : null}
              </Card>
            </>
          );
        }}
      </Loaded>
    </>
  );
}
