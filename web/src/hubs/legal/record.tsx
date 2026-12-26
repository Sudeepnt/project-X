/**
 * One record opened by its address (/b/<business>/legal/<id>). Most often a contract; a deadline, a licence
 * or a trademark is shown in its own tab, so a link from a notification always lands on something.
 */
import { useEffect } from "react";
import { Loaded } from "@/components/kit";
import { Button, EmptyState, Skeleton } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useNavigate } from "@/lib/nav";
import { bpath, useApi } from "@/lib/queries";
import { ContractPage } from "./contract";
import { hubPath } from "./parts";
import type { Calendar, Contract, IpAsset, Licence } from "./types";

function Elsewhere({ bid, id }: { bid: string; id: string }) {
  const navigate = useNavigate();
  const calendar = useApi<Calendar>(bpath(bid, "/compliance/calendar"));
  const licences = useApi<{ items: Licence[] }>(bpath(bid, "/compliance/licences"));
  const ip = useApi<{ items: IpAsset[] }>(bpath(bid, "/legal/ip"));
  const tab = calendar.data?.items.some((i) => i.id === id)
    ? "deadlines"
    : licences.data?.items.some((l) => l.id === id)
      ? "licences"
      : ip.data?.items.some((a) => a.id === id)
        ? "ip"
        : null;
  const looked = [calendar, licences, ip].every((q) => q.data !== undefined || q.error);
  useEffect(() => {
    if (tab) navigate({ to: hubPath(bid), search: { tab, open: id }, replace: true } as never);
  }, [tab, bid, id, navigate]);
  if (!tab && looked)
    return (
      <EmptyState
        title="This isn't here"
        body="It may have been removed, or the link is incomplete."
        action={
          <Button variant="primary" onClick={() => navigate({ to: hubPath(bid) as string })}>
            Go to your contracts
          </Button>
        }
      />
    );
  return (
    <div className="space-y-3" aria-busy>
      <Skeleton className="h-20" />
      <Skeleton className="h-20" />
    </div>
  );
}

export function RecordPage({ bid, id }: { bid: string; id: string }) {
  const contract = useApi<Contract>(bpath(bid, `/legal/contracts/${id}`));
  // Not a contract (or not an id at all): look for it among the other things this area keeps.
  if (contract.error instanceof ApiError && contract.error.status < 500) return <Elsewhere bid={bid} id={id} />;
  return (
    <Loaded query={contract} rows={4}>
      {(c) => <ContractPage bid={bid} contract={c} />}
    </Loaded>
  );
}
