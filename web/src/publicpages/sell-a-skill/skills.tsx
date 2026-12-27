/** The partner's skills: where each one stands, and what to do next. */
import { PackagePlus } from "lucide-react";
import { Badge, Button, Card, EmptyState } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { useAction } from "@/lib/queries";
import type { Listing, Mine } from "./types";
import { MARKET, ME, priceWord, problemWord, statusWord } from "./words";

export function SkillsTab({ mine, onOpen }: { mine: Mine; onOpen: (id: string) => void }) {
  const send = useAction((id: string) => api.post(`${MARKET}/listings/${id}/submit`), {
    invalidate: [ME],
    success: "Sent. One of us will read it. The answer shows here, and we email you.",
  });
  const submit = async (l: Listing) => {
    const sure = await ask({
      title: `Send “${l.title}” to us?`,
      body: "You can't change it while we read it. Our answer, with the reason if we send it back, shows on this page.",
      confirmLabel: "Send it",
    });
    if (sure) send.mutate(l.id);
  };
  if (!mine.listings.length)
    return (
      <Card>
        <EmptyState
          icon={<PackagePlus className="size-6" />}
          title="You have no skill yet"
          body="Start with one piece of work you know well. You can save it half done and come back."
          action={
            <Button variant="primary" onClick={() => onOpen("new")}>
              Write a skill
            </Button>
          }
        />
      </Card>
    );
  return (
    <ul className="space-y-4">
      {mine.listings.map((l) => {
        const v = l.versions[0];
        const s = v ? statusWord(v) : null;
        return (
          <li key={l.id}>
            <Card className="px-5 py-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <h2 className="flex flex-wrap items-center gap-2 text-[16px] font-semibold">
                    {l.title}
                    {l.live_version ? <Badge tone="good">On offer</Badge> : null}
                    {s && v?.status !== "approved" ? <Badge tone={s.tone}>{s.word}</Badge> : null}
                  </h2>
                  <p className="mt-0.5 text-[13px] text-muted-foreground">
                    {priceWord(l)}.{" "}
                    {l.live_version
                      ? `Used by ${formatNumber(l.installs)}. ${l.rating == null ? "Not rated yet." : `Rated ${formatNumber(l.rating)} of 5.`}`
                      : "Not on offer yet."}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {v?.status === "in_review" ? null : (
                    <Button size="sm" onClick={() => onOpen(l.id)}>
                      {v?.status === "approved" ? "Write a new version" : "Go on writing"}
                    </Button>
                  )}
                  {v?.status === "draft" && v.ok ? (
                    <Button size="sm" variant="primary" disabled={send.isPending} onClick={() => submit(l)}>
                      Send it to us
                    </Button>
                  ) : null}
                </div>
              </div>
              {v?.status === "rejected" ? (
                <p className="mt-3 rounded-xl bg-warning/12 px-3.5 py-2.5 text-sm">
                  <span className="font-medium">What has to change:</span> {v.review_note || "We gave no reason."}
                </p>
              ) : null}
              {v?.status === "draft" && !v.ok ? (
                <div className="mt-3 text-sm">
                  <p className="font-medium">Before you can send it:</p>
                  <ul className="mt-1 list-disc space-y-0.5 ps-5 text-foreground/80">
                    {v.problems.slice(0, 5).map((p) => (
                      <li key={p} className="break-words">
                        {problemWord(p)}
                      </li>
                    ))}
                  </ul>
                  {v.problems.length > 5 ? (
                    <p className="mt-1 text-muted-foreground">And {formatNumber(v.problems.length - 5)} more.</p>
                  ) : null}
                </div>
              ) : null}
            </Card>
          </li>
        );
      })}
    </ul>
  );
}
