/** The toolbox: the everyday tools people look for in a browser, built in. The AI team uses these same tools. */

import { HubPage, Loaded } from "@/components/kit";
import { Catalogue } from "@/components/toolbox/catalogue";
import type { Catalogue as Data, Door } from "@/components/toolbox/types";
import { bpath, useApi, useBid } from "@/lib/queries";
import { Made } from "./made";
import { hub } from "./meta";

export function door(bid: string): Door {
  const base = bpath(bid, "/toolbox");
  return {
    use: (key) => `${base}/use/${key}`,
    one: (id) => `${base}/uses/${id}`,
    zip: (id) => `${base}/uses/${id}/zip`,
    refresh: [`${base}/uses`],
  };
}

function Tools({ bid }: { bid: string }) {
  const data = useApi<Data>(bpath(bid, "/toolbox"));
  return (
    <Loaded query={data} rows={6}>
      {(d) => <Catalogue data={d} door={door(bid)} keeps />}
    </Loaded>
  );
}

export function Page() {
  const bid = useBid();
  return (
    <HubPage
      title={hub.title}
      subtitle="The everyday tools you would otherwise look for in a browser. Your files stay here, what a tool makes is kept for a week, and your AI team uses these same tools."
      tabs={[
        { id: "tools", label: "All tools", render: () => <Tools bid={bid} /> },
        { id: "made", label: "What was made", render: () => <Made bid={bid} /> },
      ]}
    />
  );
}
