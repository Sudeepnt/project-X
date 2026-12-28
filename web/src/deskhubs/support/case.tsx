/** One thing a client asked us: the conversation, an answer or a private note, and who has it. */
import { Check, Hand } from "lucide-react";
import { useState } from "react";
import { Composer, Conversation } from "@/components/chat";
import { Loaded } from "@/components/kit";
import { Badge, Button, Segmented, Sheet } from "@/components/ui";
import { areaById } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatWait } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import { DESK_SUPPORT, type OneAsk } from "./types";

/** `at`: "<business>.<question>", as the address keeps it. */
export function CaseSheet({ at, onClose }: { at: string | undefined; onClose: () => void }) {
  const [business, id] = (at ?? "").split(".");
  const path = business && id ? `${DESK_SUPPORT}/${business}/${id}` : null;
  const q = useApi<OneAsk>(path, { refetchInterval: 15_000 });
  return (
    <Sheet
      open={!!path}
      onOpenChange={(o) => !o && onClose()}
      title={q.data?.subject ?? "A question for us"}
      subtitle={q.data ? `${q.data.asked_by_name}, ${q.data.business}` : undefined}
    >
      {path ? <Loaded query={q}>{(r) => <Case key={r.id} r={r} path={path} onClose={onClose} />}</Loaded> : null}
    </Sheet>
  );
}

/** "/support?tab=numbers" as the client knows it: "Support". */
const screenName = (page: string) => areaById(page.split(/[/?]/)[1] ?? "")?.title ?? page;

function Case({ r, path, onClose }: { r: OneAsk; path: string; onClose: () => void }) {
  const again = { invalidate: [DESK_SUPPORT] };
  const [mode, setMode] = useState<"answer" | "note">("answer");
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const answer = useAction((solved: boolean) => api.post(`${path}/answer`, { text: text.trim(), solved }), {
    ...again,
    success: "Sent. They get it in the app and by email.",
    onSuccess: () => setText(""),
  });
  const keep = useAction(() => api.post(`${path}/note`, { text: note.trim() }), {
    ...again,
    success: "Note kept",
    onSuccess: () => setNote(""),
  });
  const take = useAction((mine: boolean) => api.post(`${path}/take`, { mine }), again);
  const solve = useAction(() => api.post(`${path}/solved`), { ...again, success: "Marked solved", onSuccess: onClose });
  const send = (solved = false) => text.trim() && !answer.isPending && answer.mutate(solved);
  const done = r.status === "solved";
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <span className="text-muted-foreground tabular">Number {r.number}</span>
        {done ? (
          <Badge tone="good">Solved{r.rating ? `, ${r.rating} of 5` : ""}</Badge>
        ) : r.waiting_minutes != null ? (
          <Badge tone="warning">Waits {formatWait(r.waiting_minutes)}</Badge>
        ) : (
          <Badge>Answered</Badge>
        )}
        <span className="text-foreground/80">
          {r.mine ? "You have it" : r.taken_by ? `${r.taken_by} has it` : "Nobody has it yet"}
        </span>
        <span className="ms-auto flex gap-2">
          <Button
            size="sm"
            icon={<Hand className="size-3.5" />}
            loading={take.isPending}
            onClick={() => take.mutate(!r.mine)}
          >
            {r.mine ? "Let it go" : "I'll take it"}
          </Button>
          {done ? null : (
            <Button
              size="sm"
              icon={<Check className="size-3.5" />}
              loading={solve.isPending}
              onClick={() => solve.mutate()}
            >
              Solved
            </Button>
          )}
        </span>
      </div>
      {r.page ? (
        <p className="rounded-xl bg-muted px-3.5 py-2.5 text-[13px] break-all text-foreground/80">
          Asked from {screenName(r.page)}
        </p>
      ) : null}
      <Conversation
        label="Conversation with the client"
        said={r.messages.map((m) => ({
          id: m.id,
          side: m.side === "client" ? "them" : m.side === "note" ? "note" : "us",
          who: m.author_name || (m.side === "client" ? r.asked_by_name : "Us"),
          body: m.body,
          at: m.at,
        }))}
      />
      <div className="space-y-3 border-t border-border pt-5">
        <Segmented
          size="sm"
          value={mode}
          onChange={setMode}
          options={[
            { value: "answer", label: "Answer" },
            { value: "note", label: "Note for us" },
          ]}
        />
        {mode === "note" ? (
          <Composer
            note
            rows={3}
            label="Note for our own people"
            placeholder="Only our people see this."
            value={note}
            onChange={setNote}
            onSend={() => note.trim() && keep.mutate()}
          >
            <span className="px-1 text-xs text-foreground/80">The client never sees it.</span>
            <Button size="sm" disabled={!note.trim()} loading={keep.isPending} onClick={() => keep.mutate()}>
              Keep the note
            </Button>
          </Composer>
        ) : (
          <Composer
            label="Your answer"
            placeholder={`Write to ${r.asked_by_name.split(" ")[0] || "them"}…`}
            value={text}
            onChange={setText}
            onSend={() => send()}
            maxLength={10_000}
          >
            <span className="ms-auto flex flex-wrap justify-end gap-2">
              <Button size="sm" disabled={!text.trim() || answer.isPending} onClick={() => send(true)}>
                Send and solve
              </Button>
              <Button
                size="sm"
                variant="primary"
                disabled={!text.trim()}
                loading={answer.isPending}
                onClick={() => send()}
              >
                Send answer
              </Button>
            </span>
          </Composer>
        )}
      </div>
    </div>
  );
}
