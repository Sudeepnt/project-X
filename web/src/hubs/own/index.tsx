/** What the business added to its own map: each kind as a list or a board, and one thing at a time. */
import { Loaded, useParam } from "@/components/kit";
import { useOwnMap } from "@/components/own/data";
import { useParams } from "@/lib/nav";
import { useBid } from "@/lib/queries";
import { KindsPage } from "./kinds";
import { ListPage } from "./list";
import { RecordPage } from "./record";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  const [asked] = useParam("kind");
  const map = useOwnMap(bid);
  return (
    <Loaded query={map} rows={6}>
      {(m) => {
        if (id) return <RecordPage key={id} bid={bid} map={m} id={id} />;
        const kind = m.kinds.find((k) => k.key === asked);
        return kind ? (
          <ListPage key={kind.key} bid={bid} map={m} kind={kind} />
        ) : (
          <KindsPage bid={bid} map={m} missing={!!asked} />
        );
      }}
    </Loaded>
  );
}
