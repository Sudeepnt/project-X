/** Tax: the returns worked out after each period, and marking one as filed. */

import { Landmark } from "lucide-react";
import { DataTable, Facts, Loaded, Section, useParam } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Badge, Button, EmptyState, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { formatDateTime, formatMoney } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { Note, TextLink, useApprove, Waiting } from "./shared";
import type { TaxReturn } from "./types";
import { day, taxStatus } from "./words";

const period = (t: TaxReturn) => `${day(t.period_start, true)} to ${day(t.period_end, true)}`;

function ReturnSheet({ bid, item, onClose }: { bid: string; item: TaxReturn | undefined; onClose: () => void }) {
  const card = useApi<{ status: string }>(item?.decision_id ? bpath(bid, `/decisions/${item.decision_id}`) : null);
  const approve = useApprove(bid, "Marked as filed. The amount to pay follows as a bill.", onClose);
  const waiting = item?.status === "ready" && card.data?.status === "pending";
  return (
    <Sheet
      open={!!item}
      onOpenChange={(o) => !o && onClose()}
      title={item ? `${item.tax_name} return` : "Tax return"}
      subtitle={item ? period(item) : undefined}
    >
      {item ? (
        <div className="space-y-5">
          <Facts
            rows={[
              [
                "Where it stands",
                <Badge key="s" tone={taxStatus(item.status).tone}>
                  {taxStatus(item.status).label}
                </Badge>,
              ],
              ["Tax collected on your invoices", formatMoney(item.output_tax_minor, item.currency)],
              ["Due on", day(item.due_date, true)],
              ["Filed", item.filed_at ? formatDateTime(item.filed_at) : null],
              ["Reference", item.reference],
            ]}
          />
          {waiting && item.decision_id ? (
            <>
              <Waiting
                bid={bid}
                id={item.decision_id}
                yes={
                  <Button
                    size="sm"
                    variant="primary"
                    loading={approve.isPending}
                    onClick={async () => {
                      const reference = await ask({
                        title: "Mark this return as filed?",
                        body: "File it with the tax office yourself first. Then type the reference they gave you.",
                        confirmLabel: "Mark as filed",
                        input: { label: "Reference from the tax office", required: true },
                      });
                      if (reference)
                        approve.mutate({ id: item.decision_id as string, body: { result: { reference } } });
                    }}
                  >
                    I have filed it
                  </Button>
                }
              >
                This return has to be filed by a person.
              </Waiting>
              <p className="text-[13px] text-muted-foreground">
                Nothing is sent to the tax office from here. After it is marked filed, the tax to pay is added to your
                bills.
              </p>
            </>
          ) : item.status === "ready" ? (
            <Note>
              File this return with the tax office, then mark it as filed on its card in{" "}
              <TextLink to={`/b/${bid}/decisions`}>Decisions</TextLink>.
            </Note>
          ) : null}
        </div>
      ) : null}
    </Sheet>
  );
}

export function TaxTab({ bid }: { bid: string }) {
  const returns = useApi<{ items: TaxReturn[] }>(bpath(bid, "/finance/tax"));
  const [openId, setOpen] = useParam("return");
  return (
    <Section
      title="Tax returns"
      subtitle="After each tax period ends, the tax on your invoices is added up here. A person files the return; the rate and the period are in Set-up."
      flush
    >
      <Loaded query={returns} rows={2}>
        {(d) => (
          <>
            <DataTable
              label="Tax returns"
              rows={d.items}
              rowKey={(t) => t.id}
              under={(t) => (t.status === "ready" && t.decision_id ? <CardHere bid={bid} id={t.decision_id} /> : null)}
              onRowClick={(t) => setOpen(t.id)}
              columns={[
                { header: "Period", cell: period },
                { header: "Tax", cell: (t) => t.tax_name, wide: true },
                { header: "Collected", align: "right", cell: (t) => formatMoney(t.output_tax_minor, t.currency) },
                { header: "Due", cell: (t) => day(t.due_date, true) },
                {
                  header: "Status",
                  cell: (t) => (
                    <span className="inline-flex flex-wrap items-center gap-2">
                      <Badge tone={taxStatus(t.status).tone}>{taxStatus(t.status).label}</Badge>
                      {t.reference ? <span className="text-[13px] text-muted-foreground">{t.reference}</span> : null}
                    </span>
                  ),
                },
              ]}
              empty={
                <EmptyState
                  icon={<Landmark className="size-5" aria-hidden />}
                  title="No tax return yet"
                  body="One appears here by itself after each tax period ends, with the tax collected and the day it is due."
                  action={<TextLink to={`/b/${bid}/books?tab=setup`}>Check the tax rate and period</TextLink>}
                />
              }
            />
            <ReturnSheet bid={bid} item={d.items.find((t) => t.id === openId)} onClose={() => setOpen(null)} />
          </>
        )}
      </Loaded>
    </Section>
  );
}
