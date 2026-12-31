/** Before a change goes live: what it does, in words, with how many records it touches. And the versions so far. */
import { CircleAlert, CircleCheck, Undo2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Loaded } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import { Wrong } from "./parts";
import type { MapChanges, MapVersion, Side } from "./types";

interface Out {
  published: number | null;
  asked: string | null;
}
const told = (o: Out, side: Side) =>
  o.asked
    ? "Sent to the owner. It is published as soon as they say yes."
    : side === "projectx"
      ? "Published. The owner was told what changed."
      : "Published. It is there for everyone now.";

export function PublishSheet({
  base,
  side,
  refresh,
  onClose,
}: {
  base: string;
  side: Side;
  /** What to read again once it is published. */
  refresh: string[];
  onClose: () => void;
}) {
  const q = useApi<MapChanges>(`${base}/changes`);
  const [note, setNote] = useState("");
  const publish = useAction(() => api.post<Out>(`${base}/publish`, { note }), {
    invalidate: refresh,
    quiet: true,
    onSuccess: (o) => {
      toast.success(told(o, side));
      onClose();
    },
  });
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="What will change"
      subtitle="Nothing is lost: what you take out is kept out of sight, and you can go back with one press."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Not yet
          </Button>
          <Button
            variant="primary"
            loading={publish.isPending}
            disabled={!q.data?.can_publish}
            onClick={() => publish.mutate()}
          >
            {q.data?.asks_owner ? "Ask the owner" : "Publish"}
          </Button>
        </>
      }
    >
      <Loaded query={q} rows={4}>
        {(c) => (
          <div className="space-y-5">
            <Wrong error={publish.error} />
            {c.changes.length ? (
              <ul className="space-y-2.5">
                {c.changes.map((x) => (
                  <li key={x.text} className="flex items-start gap-2.5 text-sm">
                    {x.stop ? (
                      <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" aria-label="In the way" />
                    ) : (
                      <CircleCheck className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                    )}
                    <span className="min-w-0 break-words">
                      {x.text}
                      {x.needs_owner && side === "projectx" ? (
                        <span className="block text-[13px] text-warning">The owner is asked about this one.</span>
                      ) : null}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">Nothing is different from the version in use.</p>
            )}
            {c.changes.some((x) => x.stop) ? (
              <p className="rounded-xl bg-warning/12 px-3.5 py-2.5 text-sm">
                What is marked is in the way. Change it on the map, then publish.
              </p>
            ) : null}
            {c.asks_owner ? (
              <p className="rounded-xl bg-muted px-3.5 py-2.5 text-sm text-foreground/80">
                This takes something with records out of sight, or shows something to more people. So the owner or an
                admin of the business says yes first; until then everything stays as it is.
              </p>
            ) : null}
            {c.can_publish ? (
              <Field label="A note for later (optional)" hint="Shown beside this version.">
                {(id) => <Input id={id} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />}
              </Field>
            ) : null}
          </div>
        )}
      </Loaded>
    </Sheet>
  );
}

export function VersionsSheet({
  base,
  side,
  refresh,
  hasDraft,
  onClose,
}: {
  base: string;
  side: Side;
  refresh: string[];
  hasDraft: boolean;
  onClose: () => void;
}) {
  const q = useApi<{ items: MapVersion[] }>(`${base}/versions`);
  const back = useAction((n: number) => api.post<Out>(`${base}/versions/${n}/back`), {
    invalidate: refresh,
    quiet: true,
    onSuccess: (o) => toast.success(o.asked ? told(o, side) : "Done. The map is as it was then."),
  });
  const press = async (n: number) => {
    const sure = await ask({
      title: n ? `Go back to version ${n}?` : "Go back to how it was before the first change?",
      body: "The map is as it was then, as a new version. What came since is kept out of sight with its records, and can come back.",
      confirmLabel: "Go back",
    });
    if (sure) back.mutate(n);
  };
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Versions of the map"
      subtitle="Each time it was published, who did it, and what changed."
    >
      <Loaded query={q} rows={4}>
        {({ items }) =>
          items.length ? (
            <div className="space-y-4">
              <Wrong error={back.error} />
              {hasDraft ? (
                <p className="rounded-xl bg-muted px-3.5 py-2.5 text-[13px] text-foreground/80">
                  There are changes that aren't published yet. Publish them or throw them away before going back.
                </p>
              ) : null}
              <ol className="divide-y divide-border">
                {items.map((v, i) => (
                  <li key={v.number} className="py-4 first:pt-0">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="flex items-center gap-2 text-sm font-semibold">
                        Version {v.number}
                        {i ? null : <Badge tone="good">In use</Badge>}
                      </h3>
                      <Undo
                        n={i ? v.number : v.number - 1}
                        first={!i}
                        disabled={hasDraft || back.isPending}
                        onPress={press}
                      />
                    </div>
                    <p className="text-[13px] text-muted-foreground">
                      {v.by || "Someone"}
                      {v.side === "projectx" ? " from Project X" : ""}, {formatDateTime(v.at)}
                    </p>
                    {v.note ? <p className="mt-1.5 text-sm">{v.note}</p> : null}
                    <ul className="mt-1.5 list-disc space-y-1 ps-4 text-[13px] text-foreground/80 marker:text-muted-foreground">
                      {v.changes.map((c) => (
                        <li key={c}>{c}</li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ol>
            </div>
          ) : (
            <EmptyState title="No versions yet" body="The first one is made when you publish your first change." />
          )
        }
      </Loaded>
    </Sheet>
  );
}

/** Beside the one in use: undo it. Beside an older one: go back to it. */
function Undo({
  n,
  first,
  disabled,
  onPress,
}: {
  n: number;
  first: boolean;
  disabled: boolean;
  onPress: (n: number) => void;
}) {
  return (
    <Button
      size="sm"
      disabled={disabled}
      icon={first ? <Undo2 className="size-4" /> : undefined}
      onClick={() => onPress(n)}
      aria-label={first ? "Undo this change" : `Go back to version ${n}`}
    >
      {first ? "Undo this change" : "Go back to this"}
    </Button>
  );
}
