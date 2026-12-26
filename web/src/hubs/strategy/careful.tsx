/** When something changed in a part of the business, the AI asks first there until the owner has looked. */
import { Eye } from "lucide-react";
import { Button } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Go, hubPath, partPath, touched } from "./parts";
import type { Conditions } from "./types";
import { partName } from "./words";

export function Careful({ bid, here }: { bid: string; here?: boolean }) {
  const now = useApi<Conditions>(bpath(bid, "/brain/conditions"));
  const looked = useAction((module: string) => api.post(bpath(bid, `/brain/conditions/${module}/reviewed`)), {
    invalidate: touched(bid),
    success: "Noted. The AI goes back to working as before there.",
  });
  const careful = Object.entries(now.data?.careful_in ?? {});
  return (
    <>
      {careful.map(([module, since]) => {
        const home = partPath(bid, module);
        return (
          <div key={module} className="mb-4 rounded-[14px] bg-[var(--warning-soft)] px-4 py-3 text-[14px]">
            <p className="font-medium">Something changed in {partName(module)}.</p>
            <p className="mt-0.5 text-text-2">
              Since {formatDate(since)} its numbers are outside what is usual, so the AI asks you before it acts there.
              Take a look, then say so here.
            </p>
            <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-2">
              <Button
                size="sm"
                variant="primary"
                icon={<Eye className="size-4" aria-hidden />}
                loading={looked.isPending}
                onClick={async () => {
                  const yes = await ask({
                    title: `Have you looked at ${partName(module)}?`,
                    body: "The AI will go back to acting as freely there as it did before.",
                    confirmLabel: "Yes, I've looked",
                  });
                  if (yes) looked.mutate(module);
                }}
              >
                I've looked
              </Button>
              {here ? null : <Go to={hubPath(bid, "score")}>See what changed</Go>}
              {home ? <Go to={home}>Open {partName(module)}</Go> : null}
            </div>
          </div>
        );
      })}
    </>
  );
}
