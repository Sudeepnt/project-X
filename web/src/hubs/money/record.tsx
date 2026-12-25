/** One record opened by its address (/b/<business>/money/<id>): an invoice, or a quote. */
import { Loaded } from "@/components/kit";
import { Button, EmptyState } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useNavigate } from "@/lib/nav";
import { bpath, useApi } from "@/lib/queries";
import { InvoicePage } from "./invoice";
import { hubPath } from "./parts";
import { QuotePage } from "./quotes";
import type { Receivables, RecordKind } from "./types";

export function RecordPage({ bid, id, info }: { bid: string; id: string; info: Receivables | undefined }) {
  const navigate = useNavigate();
  const what = useApi<RecordKind>(bpath(bid, `/finance/receivables/${id}`));
  if (what.error)
    return (
      <EmptyState
        title="This isn't here"
        body={errorMessage(what.error)}
        action={
          <Button variant="primary" onClick={() => navigate({ to: hubPath(bid) as string })}>
            Go to your invoices
          </Button>
        }
      />
    );
  return (
    <Loaded query={what}>
      {(r) =>
        r.kind === "quote" ? (
          <QuotePage bid={bid} id={r.id} />
        ) : r.invoice_id ? (
          <InvoicePage bid={bid} id={r.invoice_id} info={info} />
        ) : (
          <EmptyState
            title="This payment isn't tied to an invoice"
            body="It is listed with the other money that came in."
            action={
              <Button
                variant="primary"
                onClick={() => navigate({ to: hubPath(bid) as string, search: { tab: "payments" } as never })}
              >
                See payments
              </Button>
            }
          />
        )
      }
    </Loaded>
  );
}
