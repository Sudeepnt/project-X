/**
 * One yes for many cards. Only the ones a plain yes answers are offered: nothing that pays money, asks to choose, needs
 * something written down, or can't be taken back. Every one is listed with its title and can be left out before the yes is given.
 */
import { useQueryClient } from "@tanstack/react-query";
import { CheckCheck } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import type { WorkCard } from "@/components/floor/data";
import { AgentMark } from "@/components/floor/marks";
import { Button, Dialog, DialogContent } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { bpath } from "@/lib/queries";

export function YesToAll({ bid, cards, waiting }: { bid: string; cards: WorkCard[]; waiting: number }) {
  const [open, setOpen] = useState(false);
  // What was on offer when it was opened: a card that arrives meanwhile is never said yes to unseen.
  const [offer, setOffer] = useState<WorkCard[]>([]);
  const [left, setLeft] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const qc = useQueryClient();
  const chosen = offer.filter((c) => !left.has(c.key));
  const start = () => {
    setOffer(cards);
    setLeft(new Set());
    setOpen(true);
  };
  const go = async () => {
    setBusy(true);
    let done = 0;
    let why = "";
    // One after the other: the first ones count even when a later one is refused.
    for (const c of chosen) {
      try {
        await api.post(bpath(bid, `/decisions/${c.decision_id}/approve`), {});
        done += 1;
      } catch (e) {
        why = errorMessage(e);
      }
    }
    setBusy(false);
    setOpen(false);
    qc.invalidateQueries({ predicate: (q) => String(q.queryKey[0] ?? "").startsWith(bpath(bid, "/")) });
    const missed = chosen.length - done;
    if (done) toast.success(done === 1 ? "Yes given to 1" : `Yes given to ${formatNumber(done)}`);
    if (missed) toast.error(`${missed === 1 ? "1 still waits" : `${formatNumber(missed)} still wait`}: ${why}`);
  };
  const other = waiting - cards.length;
  return (
    <>
      <Button variant="primary" icon={<CheckCheck className="size-4" aria-hidden />} onClick={start}>
        Say yes to {formatNumber(cards.length)}
      </Button>
      <Dialog open={open} onOpenChange={(o) => (busy ? null : setOpen(o))}>
        <DialogContent
          wide
          title="Say yes to these"
          description={
            other > 0
              ? `Untick what you want to look at first. ${other === 1 ? "1 other needs" : `${formatNumber(other)} others need`} a closer look: money goes out, there is something to choose, or it can't be taken back. ${other === 1 ? "It stays" : "They stay"} on the board.`
              : "Untick what you want to look at first."
          }
        >
          <ul className="-mx-2 max-h-[50vh] overflow-y-auto">
            {offer.map((c) => (
              <li key={c.key}>
                <label className="flex min-h-12 cursor-pointer items-center gap-3 rounded-lg px-2 py-2 hover:bg-muted/60">
                  <input
                    type="checkbox"
                    checked={!left.has(c.key)}
                    disabled={busy}
                    onChange={() => {
                      const next = new Set(left);
                      if (!next.delete(c.key)) next.add(c.key);
                      setLeft(next);
                    }}
                    className="size-4 shrink-0 accent-brand"
                  />
                  <AgentMark agent={c.agent} size={26} />
                  <span className="min-w-0">
                    <span className="line-clamp-2 text-sm leading-5 [overflow-wrap:anywhere]">{c.title}</span>
                    <span className="block text-xs text-muted-foreground">{c.agent_title}</span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          <div className="mt-4 flex flex-wrap justify-end gap-2">
            <Button disabled={busy} onClick={() => setOpen(false)}>
              Not now
            </Button>
            <Button variant="primary" loading={busy} disabled={!chosen.length} onClick={go}>
              {chosen.length ? `Yes to ${formatNumber(chosen.length)}` : "None picked"}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
