/** Software seats that are paid for and not used, found a month before each renewal. */

import { Armchair } from "lucide-react";
import { useState } from "react";
import { FormSheet, Loaded, Section } from "@/components/kit";
import { HandHere } from "@/components/review";
import { Button, EmptyState, Field, Input } from "@/components/ui";
import { formatDay, formatMoney } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { Go, Notice, officePath, Pill, useTick } from "./parts";
import type { SeatReview } from "./types";
import { perWord, said, type Word, waits } from "./words";

function word(r: SeatReview): Word {
  if (r.status === "done") return { label: "Done", tone: "good" };
  if (said(r) === "yes") return { label: "Being saved", tone: "accent" };
  if (said(r) === "no") return { label: "You kept them", tone: "neutral" };
  return { label: "To look at", tone: "warning" };
}
const paid = (r: SeatReview) => (r.seats_paid === 1 ? "You pay for 1 seat" : `You pay for ${r.seats_paid} seats`);
const used = (r: SeatReview) =>
  r.seats_used === 0
    ? "nobody is noted as using it"
    : r.seats_used === 1
      ? "1 person is noted as using it"
      : `${r.seats_used} people are noted as using it`;

export function SeatsTab({ bid, onOpen }: { bid: string; onOpen: (id: string) => void }) {
  const list = useApi<{ items: SeatReview[] }>(bpath(bid, "/admin/seat-reviews"));
  const [cutting, setCutting] = useState<SeatReview | null>(null);
  return (
    <>
      <Section
        title="Seats you pay for and don't use"
        subtitle="A month before an app renews, the seats you pay for are compared with the people who have it."
        flush
      >
        <Loaded query={list} rows={3}>
          {(d) =>
            d.items.length ? (
              <>
                <ul className="divide-y divide-border border-t border-border">
                  {d.items.map((r) => (
                    <li key={r.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-4">
                      <div className="min-w-0 flex-1 basis-64">
                        <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                          <button
                            type="button"
                            className="text-start hover:underline"
                            onClick={() => onOpen(r.asset_id)}
                          >
                            {r.asset_name ?? "An app no longer on the list"}
                          </button>
                          <Pill word={word(r)} />
                        </p>
                        <p className="mt-0.5 text-sm text-foreground/80">
                          {paid(r)}, and {used(r)}. It renews on {formatDay(r.renews_on)}.
                        </p>
                        {r.status === "done" ? (
                          <p className="mt-0.5 text-sm text-success">
                            {r.saved_minor
                              ? `Saved ${formatMoney(r.saved_minor, r.currency ?? undefined)} ${perWord(r.billing)}.`
                              : "Nothing was cut."}
                          </p>
                        ) : (
                          <p className="mt-0.5 text-sm">
                            Cutting them saves {formatMoney(r.saving_minor, r.currency ?? undefined)}{" "}
                            {perWord(r.billing)}.
                          </p>
                        )}
                      </div>
                      {r.status !== "done" && waits(r) && r.decision_id ? (
                        <>
                          <Button onClick={() => setCutting(r)}>I changed it</Button>
                          <HandHere bid={bid} id={r.decision_id} className="basis-full" />
                        </>
                      ) : null}
                    </li>
                  ))}
                </ul>
                <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground">
                  Someone uses it and isn't counted?{" "}
                  <Go to={officePath(bid)} search={{ tab: "access" }}>
                    Note that they have it
                  </Go>{" "}
                  before you cut anything.
                </p>
              </>
            ) : (
              <EmptyState
                icon={<Armchair className="size-5" aria-hidden />}
                title="No unused seats found"
                body="Add the apps you pay for, with their number of seats and renewal day. You'll hear here when some of them go unused."
                action={
                  <Go to={officePath(bid)} search={{ tab: "things" }}>
                    Go to equipment and software
                  </Go>
                }
              />
            )
          }
        </Loaded>
      </Section>
      {cutting ? <CutForm bid={bid} r={cutting} onClose={() => setCutting(null)} /> : null}
    </>
  );
}

function CutForm({ bid, r, onClose }: { bid: string; r: SeatReview; onClose: () => void }) {
  const [seats, setSeats] = useState(String(r.seats_used));
  const n = seats === "" ? null : Number(seats);
  const tooMany = n !== null && n > r.seats_paid;
  const done = useTick(bid, "Saved. The new cost is on your list in a moment.", onClose);
  return (
    <FormSheet
      open
      onClose={onClose}
      title={`${r.asset_name ?? "This app"}: how many seats now?`}
      subtitle="Change it with the seller first. Then write the new number here, so your list and the saving are right."
      submit={n === 0 ? "It is cancelled" : "Save the new number"}
      pending={done.isPending}
      disabled={n === null || tooMany}
      onSubmit={() => r.decision_id && done.mutate({ decision: r.decision_id, result: { new_seats: n } })}
    >
      <Notice>
        {paid(r)}, and {used(r)}.
      </Notice>
      <Field
        label="Seats you pay for from now on"
        hint="Write 0 if you cancelled it altogether. Write the old number if you decided to keep them all."
        error={tooMany ? `That is more than the ${r.seats_paid} you had. Change the app on your list instead.` : null}
      >
        {(id) => (
          <Input
            id={id}
            inputMode="numeric"
            className="tabular"
            value={seats}
            onChange={(e) => setSeats(e.target.value.replace(/\D/g, "").slice(0, 5))}
          />
        )}
      </Field>
    </FormSheet>
  );
}
