/** Who reviews what: every kind of work this business sees, with one choice each. "Everything" stands for the rest. */
import { useState } from "react";
import { Button, Select, Sheet, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import type { Included } from "@/lib/checks";
import { formatMoney, formatNumber } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, useAction, useApi, useMe } from "@/lib/queries";
import { TEAM } from "./review";

interface Kind {
  scope: string;
  title: string;
  to: "founder" | "team" | "projectx";
  assignee_id: string | null;
  own_rule: boolean;
  waiting: number;
}
interface Person {
  user_id: string;
  name: string;
  role: string;
}
interface Wallet {
  currency: string;
  touch_price_minor: number;
  included: Included;
  touches_left: number | null;
}

export function WhoReviews({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const me = useMe().data;
  const role = me?.businesses.find((b) => b.id === bid)?.role;
  const may = role === "owner" || role === "admin";
  const kinds = useApi<{ kinds: Kind[] }>(open ? bpath(bid, "/help/kinds") : null).data?.kinds;
  const people = (useApi<Person[]>(open ? bpath(bid, "/members") : null).data ?? []).filter(
    (p) => p.user_id !== me?.user?.id && p.role !== "viewer",
  );
  const wallet = useApi<Wallet>(open ? bpath(bid, "/wallet") : null).data;
  const each = wallet ? formatMoney(wallet.touch_price_minor, wallet.currency) : "";
  const everything = kinds?.find((k) => k.scope === "*");
  const [rest, setRest] = useState(false);
  // What waits, or what they already chose for, comes first; the quiet kinds are one press away.
  const shown = (kinds ?? []).filter((k) => rest || k.scope === "*" || k.waiting || k.own_rule);
  const save = useAction(
    ({ k, to }: { k: Kind; to: string }) => {
      const path = bpath(bid, "/help/rules");
      // The same as "Everything": no choice of its own is needed, so it follows along when that changes.
      const same = to === (everything?.assignee_id ?? everything?.to ?? "founder");
      if (k.scope !== "*" ? same : to === "founder")
        return k.own_rule ? api.delete(`${path}/${encodeURIComponent(k.scope)}`) : Promise.resolve();
      const known = to === "founder" || to === "projectx";
      return api.put(path, {
        scope: k.scope,
        to: to === "founder" ? "me" : known ? to : "team",
        assignee_id: known ? null : to,
      });
    },
    { invalidate: [bpath(bid, "/help"), bpath(bid, "/decisions")], success: "Saved. It counts from the next one on." },
  );
  return (
    <Sheet
      open={open}
      onOpenChange={(o) => !o && onClose()}
      title="Who reviews what"
      subtitle="Choose who gets each kind of work first when it waits for a yes."
    >
      {!kinds ? (
        <div className="space-y-3">
          <Skeleton className="h-14" />
          <Skeleton className="h-14" />
          <Skeleton className="h-14" />
        </div>
      ) : (
        <div className="space-y-5">
          <ul className="divide-y divide-border">
            {shown.map((k) => (
              <li key={k.scope} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3 first:pt-0">
                <div className="min-w-0 basis-full sm:flex-1 sm:basis-40">
                  <p className="text-sm font-medium">{k.title}</p>
                  <p className="text-[13px] text-muted-foreground">
                    {k.scope === "*"
                      ? "What you don't choose for below"
                      : k.waiting
                        ? `${formatNumber(k.waiting)} waiting for you now`
                        : "Nothing waiting for you now"}
                  </p>
                </div>
                <Select
                  aria-label={`Who reviews: ${k.title}`}
                  className="w-full sm:w-52"
                  disabled={!may || save.isPending}
                  value={k.assignee_id ?? k.to}
                  onChange={(e) => save.mutate({ k, to: e.target.value })}
                >
                  <option value="founder">I review it myself</option>
                  <option value="projectx">{TEAM}</option>
                  {people.map((p) => (
                    <option key={p.user_id} value={p.user_id}>
                      {p.name}
                    </option>
                  ))}
                </Select>
              </li>
            ))}
          </ul>
          {shown.length < kinds.length ? (
            <Button variant="ghost" size="sm" onClick={() => setRest(true)}>
              Show {formatNumber(kinds.length - shown.length)} more with nothing waiting
            </Button>
          ) : null}
          <div className="space-y-2 rounded-xl bg-muted p-4 text-[13px] text-foreground/80">
            {wallet ? (
              <p>
                {wallet.included.a_month === 0
                  ? `The ${TEAM} costs ${each} for each one they finish.`
                  : `Your plan includes ${
                      wallet.included.a_month === null
                        ? "as many checks by our people as you like"
                        : `${formatNumber(wallet.included.a_month)} checks by our people a month, ${formatNumber(wallet.included.left)} left now. After those each one costs ${each}`
                    }, only when it's done.`}{" "}
                {wallet.touches_left === 0
                  ? "There is nothing left to send with now, so work stays with you until there is."
                  : null}{" "}
                <Link to={`/b/${bid}/help` as never} className="font-medium text-link hover:underline">
                  See your balance
                </Link>
              </p>
            ) : null}
            <p>Large payments still need a second person's yes, and posts you put up by hand always stay with you.</p>
            {may ? null : <p>Only the owner or an admin can change this.</p>}
          </div>
        </div>
      )}
    </Sheet>
  );
}
