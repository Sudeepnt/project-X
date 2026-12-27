import { ArrowRight, BookOpen, CheckCircle2, Circle, Globe, Plug, Target } from "lucide-react";
import { Card, CardHeader } from "@/components/ui";
import { cn } from "@/lib/cn";
import { Link } from "@/lib/nav";
import { bpath, gpath, useApi } from "@/lib/queries";
import type { Goal, PlatformInfo } from "@/lib/types";

/** The first few things a new business does. Gone once all are done. The goal is asked for here and nowhere else. */
export function Setup({ bid }: { bid: string }) {
  const { data: brand } = useApi<{ current: { status: string } | null; draft: unknown }>(gpath(bid, "/brand-book"));
  const { data: channels } = useApi<{ platforms: PlatformInfo[] }>(gpath(bid, "/channels"));
  const { data: goals } = useApi<{ active: Goal | null }>(gpath(bid, "/goals"));
  const sites = useApi<{ items: { status: string }[] }>(bpath(bid, "/product/sites"));
  if (!brand || !channels || !goals || (!sites.data && !sites.error)) return null;
  const steps = [
    {
      done: brand.current?.status === "approved",
      label: "Approve your brand book",
      body: "Voice, audience and positioning. Every post is checked against it.",
      to: "brand",
      icon: <BookOpen className="size-4" />,
    },
    {
      done: !sites.data || sites.data.items.some((s) => s.status === "published"),
      label: "Make your website",
      body: "Say what you do and what you sell. It remembers visitors and brings them back to ask for it.",
      to: "website",
      icon: <Globe className="size-4" />,
    },
    {
      done: channels.platforms.some((p) => p.accounts.length > 0),
      label: "Connect a channel",
      body: "Instagram, X, LinkedIn, Telegram and more. Or practise with simulated ones.",
      to: "channels",
      icon: <Plug className="size-4" />,
    },
    {
      done: !!goals.active,
      label: "Set one main goal",
      body: "We'll forecast it, pick campaigns, and pace it every day.",
      to: "goals/new",
      icon: <Target className="size-4" />,
    },
  ];
  if (steps.every((s) => s.done)) return null;
  const doneCount = steps.filter((s) => s.done).length;
  return (
    <Card>
      <CardHeader title="Get set up" subtitle={`${doneCount} of ${steps.length} done`} />
      <ol className="px-2 pb-2">
        {steps.map((s) => (
          <li key={s.label}>
            <Link
              to={`/b/${bid}/${s.to}` as string}
              className="flex items-center gap-3 rounded-[12px] px-3 py-3 hover:bg-fill-2"
            >
              {s.done ? (
                <CheckCircle2 className="size-5 shrink-0 text-good" aria-label="Done" />
              ) : (
                <Circle className="size-5 shrink-0 text-faint" aria-label="Not done yet" />
              )}
              <div className="min-w-0 flex-1">
                <div
                  className={cn(
                    "text-[14px] font-medium",
                    s.done && "text-muted line-through decoration-hairline-strong",
                  )}
                >
                  {s.label}
                </div>
                {s.done ? null : <div className="text-[13px] text-muted">{s.body}</div>}
              </div>
              {!s.done ? <ArrowRight className="size-4 text-faint" /> : null}
            </Link>
          </li>
        ))}
      </ol>
    </Card>
  );
}
