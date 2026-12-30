/** What the toolbox made lately, by you, your team or the AI, with the files still kept. */
import { Bot, PocketKnife, User } from "lucide-react";
import { useState } from "react";
import { Loaded, Section, useParam } from "@/components/kit";
import { Result } from "@/components/toolbox/result";
import type { Catalogue, Use } from "@/components/toolbox/types";
import { Badge, Button, EmptyState, Segmented, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDay, timeAgo } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { door } from "./index";

type By = "all" | "person" | "ai";

const whoWord = (u: Use) => (u.by === "person" ? (u.by_name ?? "Someone here") : "The AI team");

function Opened({ bid, id, onClose }: { bid: string; id: string; onClose: () => void }) {
  const path = bpath(bid, `/toolbox/uses/${id}`);
  const use = useApi<Use>(path, {
    refetchInterval: (d) => (d && (d.status === "waiting" || d.status === "working") ? 1000 : false),
  });
  const tools = useApi<Catalogue>(bpath(bid, "/toolbox"));
  const remove = useAction(() => api.delete(path), {
    invalidate: [bpath(bid, "/toolbox/uses")],
    success: "Removed",
    onSuccess: onClose,
  });
  const u = use.data;
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={u?.title ?? "What was made"}
      subtitle={
        u?.created_at
          ? `${whoWord(u)}, ${timeAgo(u.created_at)}.${u.cleared ? " Its files are no longer kept." : u.outputs.length && u.kept_until ? ` Files kept until ${formatDay(u.kept_until)}.` : ""}`
          : undefined
      }
      footer={
        <>
          {u && !u.cleared ? (
            <Button
              loading={remove.isPending}
              onClick={async () => {
                if (
                  await ask({
                    title: "Remove this now?",
                    body: "Its files are deleted now instead of in a few days. This can't be undone.",
                    confirmLabel: "Remove",
                    destructive: true,
                  })
                )
                  remove.mutate();
              }}
            >
              Remove now
            </Button>
          ) : null}
          <Button variant="primary" onClick={onClose}>
            Close
          </Button>
        </>
      }
    >
      <Loaded query={use} rows={3}>
        {(d) => (
          <div className="space-y-4">
            {d.inputs?.length ? (
              <p className="text-[13px] text-muted-foreground">From: {d.inputs.map((f) => f.name).join(", ")}</p>
            ) : null}
            <Result use={d} door={door(bid)} tools={tools.data?.tools ?? []} />
          </div>
        )}
      </Loaded>
    </Sheet>
  );
}

export function Made({ bid }: { bid: string }) {
  const [by, setBy] = useState<By>("all");
  const [open, setOpen] = useParam("made");
  const list = useApi<{ items: Use[] }>(bpath(bid, `/toolbox/uses?limit=50${by === "all" ? "" : `&by=${by}`}`), {
    refetchInterval: (d) => (d?.items.some((u) => u.status === "waiting" || u.status === "working") ? 2000 : false),
    keep: true,
  });
  return (
    <Section
      title="What was made"
      subtitle="Files are kept for a week, then removed. The line saying what was done stays a month."
      action={
        <Segmented
          size="sm"
          value={by}
          onChange={setBy}
          options={[
            { value: "all", label: "Everything" },
            { value: "person", label: "By people" },
            { value: "ai", label: "By the AI" },
          ]}
        />
      }
      flush
    >
      <Loaded query={list} rows={4}>
        {(d) =>
          d.items.length ? (
            <ul className="divide-y divide-border border-t border-border">
              {d.items.map((u) => (
                <li key={u.id}>
                  <button
                    type="button"
                    onClick={() => setOpen(u.id)}
                    className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3.5 text-start transition-colors hover:bg-muted/50"
                  >
                    <span className="flex size-8 shrink-0 items-center justify-center rounded-lg border border-border text-muted-foreground">
                      {u.by === "person" ? (
                        <User className="size-4" aria-hidden />
                      ) : (
                        <Bot className="size-4" aria-hidden />
                      )}
                    </span>
                    <span className="min-w-0 flex-1 basis-56">
                      <span className="block text-sm font-medium">{u.title}</span>
                      <span className="block truncate text-[13px] text-foreground/75">
                        {u.status === "failed"
                          ? (u.error ?? "It didn't work")
                          : u.status === "done"
                            ? u.note
                            : "Working on it…"}
                      </span>
                    </span>
                    {u.status === "failed" ? <Badge tone="critical">Didn't work</Badge> : null}
                    {u.status === "done" && u.outputs.length && !u.cleared ? (
                      <Badge>{u.outputs.length === 1 ? "1 file" : `${u.outputs.length} files`}</Badge>
                    ) : null}
                    <span className="text-[13px] text-muted-foreground">
                      {whoWord(u)} · {timeAgo(u.created_at)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              icon={<PocketKnife aria-hidden />}
              title={by === "ai" ? "The AI team hasn't used a tool yet" : "Nothing made yet"}
              body="When you or your AI team use a tool, what it made shows here, ready to download for a week."
            />
          )
        }
      </Loaded>
      {open ? <Opened bid={bid} id={open} onClose={() => setOpen(null)} /> : null}
    </Section>
  );
}
