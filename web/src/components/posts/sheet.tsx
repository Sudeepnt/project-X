/** One post, from draft to posted: where it stands, how it looks on each platform, and the next thing to do. */
import { Archive, CalendarClock, Check, RefreshCw } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { ChecksList } from "@/components/decision";
import { HandedBack, ReviewChoices, useCard, useChoice, WithUs } from "@/components/review";
import { Badge, Button, Dialog, DialogContent, PlatformMark, Sheet, Skeleton, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, gpath, useAction, useApi } from "@/lib/queries";
import type { ContentItem, Decision, Variant } from "@/lib/types";
import { touches, useFaces } from "./data";
import { changed, type Draft, draftOf, Version } from "./version";
import { ChangeWhen } from "./when";
import { CAN_MOVE, stateOf } from "./words";

/** Look often while something is under way, seldom otherwise. */
const every = (i?: ContentItem) => {
  if (!i) return false as const;
  const going = i.posts?.some(
    (p) =>
      p.status === "publishing" ||
      p.take_down === "asked" ||
      (p.status === "queued" && new Date(p.scheduled_at ?? 0).getTime() < Date.now() + 60_000),
  );
  // Said yes, or said it is posted: the record of it follows in a moment.
  const soon = ["scheduled", "published"].includes(i.state) && !i.posts?.length;
  return i.state === "writing" || going || soon ? 2_000 : 30_000;
};

export function PostSheet({ bid, id, onClose }: { bid: string; id: string | null; onClose: () => void }) {
  const q = useApi<ContentItem>(id ? gpath(bid, `/content/${id}`) : null, { refetchInterval: every });
  const item = q.data;
  const { platforms, faceOf, looking } = useFaces(bid);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [at, setAt] = useState<string | null>(null);
  const [moving, setMoving] = useState(false);
  const [refusing, setRefusing] = useState(false);
  const [apart, setApart] = useState(false); // change the words in this place only
  const [testing, setTesting] = useState<Variant | null>(null);
  const waits = ["to_approve", "with_us"].includes(item?.state ?? "");
  const card = useCard(bid, waits ? item?.card_id : null);
  const [choice, setChoice] = useChoice(id);
  // biome-ignore lint/correctness/useExhaustiveDependencies: another post starts clean
  useEffect(() => {
    setDrafts({});
    setAt(null);
    setMoving(false);
    setRefusing(false);
    setApart(false);
  }, [id]);

  const inv = touches(bid);
  const path = gpath(bid, `/content/${id}`);
  const versions = item?.variants ?? [];
  const edited = versions.filter((v) => changed(v, drafts[v.id]));
  const save = useAction(
    () =>
      Promise.all(
        edited.map((v) => {
          const d = drafts[v.id] ?? draftOf(v);
          return api.patch(gpath(bid, `/variants/${v.id}`), {
            text: d.text,
            thread: d.thread.filter((t) => t.trim()),
            ...(d.title !== (v.title ?? "") ? { title: d.title } : {}),
          });
        }),
      ),
    { invalidate: inv, onSuccess: () => setDrafts({}) },
  );
  const move = useAction((iso: string) => api.patch(path, { planned_for: iso }), {
    invalidate: inv,
    onSuccess: () => setMoving(false),
  });
  const yes = useAction(
    async (now: boolean) => {
      if (now) await api.patch(path, { planned_for: new Date().toISOString() });
      // Its time may have made a new card, so ask which one waits.
      const fresh = now ? await api.get<ContentItem>(path) : item;
      return api.post<Decision>(bpath(bid, `/decisions/${fresh?.card_id}/approve`), {});
    },
    {
      invalidate: inv,
      success: (d) => (d.status === "pending" ? "Your yes is in. It also needs a second person's yes." : ""),
    },
  );
  const stop = useAction(() => api.post(`${path}/stop`), { invalidate: inv });
  const check = useAction(() => api.post<ContentItem>(`${path}/check`), {
    invalidate: inv,
    success: (r) => (r.state === "blocked" ? "Still stopped. See what is marked." : "Checked"),
  });
  const again = useAction(() => api.post(`${path}/regenerate`), { invalidate: inv, success: "Writing it again" });
  const away = useAction(() => api.post(`${path}/archive`), {
    invalidate: inv,
    success: "Put away",
    onSuccess: onClose,
  });

  const state = item?.state ?? "";
  const s = stateOf(state);
  const can = !!item && !looking && state !== "writing";
  const open = versions.find((v) => v.id === at) ?? versions[0];
  // Places that carry the same words as the open one and can still change.
  const same = open
    ? versions.filter((v) => v.id !== open.id && v.status !== "published" && v.text === open.text && !v.thread.length)
    : [];
  const put = (v: Variant, d: Draft | undefined) =>
    setDrafts((all) => {
      const next = { ...all };
      const others = apart || v.thread.length ? [] : same;
      for (const x of [v, ...others]) {
        if (!d) delete next[x.id];
        else next[x.id] = x.id === v.id ? d : { ...(next[x.id] ?? draftOf(x)), text: d.text };
      }
      return next;
    });
  const ahead = item?.planned_for && new Date(item.planned_for).getTime() > Date.now();
  const sent = item?.posts?.some((p) => ["published", "publishing", "deleted"].includes(p.status));
  const checks = Object.fromEntries(Object.entries(item?.checks ?? {}).filter(([k]) => k !== "outcome"));

  let footer: ReactNode = null;
  if (item && can) {
    if (edited.length)
      footer = (
        <>
          <Button variant="ghost" onClick={() => setDrafts({})}>
            Undo changes
          </Button>
          <Button variant="primary" loading={save.isPending} onClick={() => save.mutate()}>
            Save changes
          </Button>
        </>
      );
    else if (state === "to_approve" && choice !== "me") footer = null;
    else if (state === "to_approve" && refusing)
      footer = <WhyNot bid={bid} card={item.card_id ?? ""} onDone={() => setRefusing(false)} />;
    else if (state === "to_approve")
      footer = (
        <>
          <Button variant="ghost" className="me-auto" onClick={() => setRefusing(true)}>
            No
          </Button>
          {ahead ? (
            <Button loading={yes.isPending && yes.variables === true} onClick={() => yes.mutate(true)}>
              Yes, post it now
            </Button>
          ) : null}
          <Button
            variant="primary"
            icon={<Check className="size-4" />}
            loading={yes.isPending && yes.variables === false}
            onClick={() => yes.mutate(false)}
          >
            {ahead ? "Yes, at that time" : "Yes, post it"}
          </Button>
        </>
      );
    else if (state === "scheduled" && item.posts?.some((p) => p.status === "queued"))
      footer = (
        <>
          <Button variant="ghost" className="me-auto" loading={stop.isPending} onClick={() => stop.mutate()}>
            Stop it
          </Button>
          <Button loading={move.isPending} onClick={() => move.mutate(new Date().toISOString())}>
            Post it now
          </Button>
        </>
      );
    else if (["turned_down", "missed", "draft", "archived"].includes(state) && !moving)
      footer = (
        <Button variant="primary" icon={<CalendarClock className="size-4" />} onClick={() => setMoving(true)}>
          Pick a time
        </Button>
      );
    else if (state === "blocked")
      footer = (
        <Button variant="primary" loading={check.isPending} onClick={() => check.mutate()}>
          Check it again
        </Button>
      );
  }

  return (
    <Sheet
      open={!!id}
      onOpenChange={async (o) => {
        if (o) return;
        if (edited.length) {
          const leave = await ask({
            title: "Leave without saving?",
            body: "The words you changed are not saved.",
            confirmLabel: "Leave",
            destructive: true,
          });
          if (!leave) return;
        }
        onClose();
      }}
      title={item?.title ?? (q.error ? "This post can't be opened" : "One moment")}
      footer={footer}
    >
      {!item ? (
        q.error ? (
          <p className="text-sm text-muted-foreground">It may have been removed. Close this and pick another one.</p>
        ) : (
          <Skeleton className="h-64" />
        )
      ) : (
        <div className="space-y-5">
          <div className="rounded-2xl bg-muted p-4" aria-live="polite">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={s.tone}>{s.word}</Badge>
              {item.planned_for && !["published", "removed", "archived"].includes(state) ? (
                <span className={cn("text-sm", !ahead && state !== "scheduled" && "text-muted-foreground")}>
                  {state === "to_approve" && !ahead ? "As soon as you say yes" : formatDateTime(item.planned_for)}
                </span>
              ) : null}
              {can &&
              CAN_MOVE.has(state) &&
              !moving &&
              ["to_approve", "with_us", "scheduled", "by_hand", "needs_picture", "failed"].includes(state) ? (
                <button
                  type="button"
                  onClick={() => setMoving(true)}
                  className="ms-auto text-[13px] font-medium text-link hover:underline"
                >
                  Change the time
                </button>
              ) : null}
            </div>
            <p className="mt-1.5 text-[13px] text-foreground/80">{s.says}</p>
            {moving ? (
              <ChangeWhen
                planned={item.planned_for}
                saving={move.isPending}
                submit={["to_approve", "with_us", "scheduled"].includes(state) ? "Change the time" : "Ask for my yes"}
                onSave={(iso) => move.mutate(iso)}
                onCancel={() => setMoving(false)}
              />
            ) : null}
            {looking && state === "to_approve" ? (
              <p className="mt-2 text-[13px] text-muted-foreground">
                Someone who can make changes here has to say yes.
              </p>
            ) : null}
          </div>

          {card && can && state === "to_approve" && !edited.length ? (
            <>
              <HandedBack d={card} />
              <ReviewChoices bid={bid} d={card} choice={choice} onChoice={setChoice} onSent={() => setChoice("me")} />
            </>
          ) : null}
          {card && state === "with_us" ? <WithUs bid={bid} d={card} /> : null}

          {state === "blocked" ? <ChecksList checks={checks as never} /> : null}
          {state === "writing" ? <Skeleton className="h-56" /> : null}

          {versions.length > 1 ? (
            <div role="tablist" aria-label="Where it goes" className="flex flex-wrap gap-2">
              {versions.map((v) => {
                const on = v.id === open?.id;
                const p = item.posts?.find((x) => x.variant_id === v.id);
                const bad = p?.status === "failed" || !!v.spec.specs?.issues.length || !!item.hand_cards[v.id];
                return (
                  <button
                    key={v.id}
                    type="button"
                    role="tab"
                    aria-selected={on}
                    onClick={() => setAt(v.id)}
                    className={cn(
                      "flex items-center gap-2 rounded-full py-1 ps-1 pe-3 text-[13px] ring-1",
                      on ? "bg-accent ring-ring" : "ring-border text-foreground/80 hover:bg-muted",
                    )}
                  >
                    <PlatformMark platform={v.platform} size={20} />
                    {v.platform_label}
                    {bad ? (
                      <span role="img" aria-label="Needs you" className="size-1.5 rounded-full bg-warning" />
                    ) : null}
                    {changed(v, drafts[v.id]) ? <span className="text-muted-foreground">edited</span> : null}
                  </button>
                );
              })}
            </div>
          ) : null}

          {open ? (
            <Version
              key={open.id}
              bid={bid}
              v={open}
              platform={platforms?.find((p) => p.key === open.platform)}
              face={faceOf(open)}
              post={item.posts?.find((p) => p.variant_id === open.id && p.status !== "cancelled")}
              handCard={item.hand_cards[open.id]}
              editable={can && !["archived", "with_us"].includes(state)}
              draft={drafts[open.id]}
              setDraft={(d) => put(open, d)}
              shared={
                same.length && !open.thread.length
                  ? { labels: same.map((v) => v.platform_label).join(", "), on: !apart, set: (on) => setApart(!on) }
                  : undefined
              }
              onTest={state === "to_approve" && item.source_type !== "ab_test" ? () => setTesting(open) : undefined}
            />
          ) : null}

          {state !== "writing" ? (
            <details className="group rounded-2xl ring-1 ring-border">
              <summary className="cursor-pointer px-4 py-3 text-[13px] font-medium select-none">
                What it is based on, and more
              </summary>
              <div className="space-y-4 px-4 pb-4">
                {item.core_idea ? (
                  <p dir="auto" className="text-sm leading-relaxed break-words">
                    {item.core_idea}
                  </p>
                ) : null}
                {state !== "blocked" ? <ChecksList checks={checks as never} /> : null}
                {can ? (
                  <div className="flex flex-wrap gap-2">
                    {!sent && state !== "scheduled" ? (
                      <Button
                        size="sm"
                        icon={<RefreshCw className="size-3.5" />}
                        loading={again.isPending}
                        onClick={async () =>
                          (await ask({
                            title: item.ai_generated ? "Write it again?" : "Let AI write it from your words?",
                            body: "The words you see now are replaced. You see the new ones before anything goes out.",
                            confirmLabel: "Write it",
                          })) && again.mutate()
                        }
                      >
                        {item.ai_generated ? "Write it again" : "Let AI write it"}
                      </Button>
                    ) : null}
                    {state !== "archived" ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        icon={<Archive className="size-3.5" />}
                        loading={away.isPending}
                        onClick={async () =>
                          (state !== "scheduled" ||
                            (await ask({
                              title: "Put it away?",
                              body: "It is scheduled. If you put it away, it won't go out.",
                              confirmLabel: "Put it away",
                              destructive: true,
                            }))) &&
                          away.mutate()
                        }
                      >
                        Put it away
                      </Button>
                    ) : null}
                    {item.campaign_id ? (
                      <Link
                        to={`/b/${bid}/campaigns/${item.campaign_id}` as never}
                        className="self-center text-[13px] text-link hover:underline"
                      >
                        See its campaign
                      </Link>
                    ) : null}
                  </div>
                ) : null}
              </div>
            </details>
          ) : null}
        </div>
      )}
      {item && testing ? <TwoVersions bid={bid} id={item.id} v={testing} onClose={() => setTesting(null)} /> : null}
    </Sheet>
  );
}

/** A no teaches us something, so we ask for the reason in one tap. */
function WhyNot({ bid, card, onDone }: { bid: string; card: string; onDone: () => void }) {
  const { data: reasons } = useApi<{ code: string; label: string }[]>(bpath(bid, "/decisions/reasons"));
  const no = useAction((code: string) => api.post(bpath(bid, `/decisions/${card}/reject`), { reason_code: code }), {
    invalidate: touches(bid),
    success: "It won't go out. We learn from it.",
    onSuccess: onDone,
  });
  return (
    <div className="w-full space-y-2.5">
      <p className="text-[13px] font-medium">What is wrong with it?</p>
      <div className="flex flex-wrap gap-2">
        {reasons?.map((r) => (
          <Button
            key={r.code}
            size="sm"
            loading={no.isPending && no.variables === r.code}
            onClick={() => no.mutate(r.code)}
          >
            {r.label}
          </Button>
        ))}
        <Button size="sm" variant="ghost" onClick={onDone}>
          Go back
        </Button>
      </div>
    </div>
  );
}

function TwoVersions({ bid, id, v, onClose }: { bid: string; id: string; v: Variant; onClose: () => void }) {
  const [text, setText] = useState("");
  const start = useAction(
    () => api.post(gpath(bid, "/experiments"), { content_id: id, platform: v.platform, text_b: text }),
    {
      invalidate: touches(bid),
      success: "Added. Say yes to the post and both go out, two days apart.",
      onSuccess: onClose,
    },
  );
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        title={`Test two versions on ${v.platform_label}`}
        description="Write it another way. The second one goes out at the same hour two days later. We name a winner only when the difference is clear."
        wide
      >
        <div className="space-y-3">
          <div
            dir="auto"
            className="rounded-xl bg-muted p-3 text-[13px] break-words whitespace-pre-wrap text-foreground/80"
          >
            {v.text}
          </div>
          <Textarea
            aria-label="The second version"
            rows={6}
            placeholder="Another opening, another angle, or something else to do at the end"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <div className="flex justify-end">
            <Button
              variant="primary"
              disabled={!text.trim() || text.trim() === v.text.trim()}
              loading={start.isPending}
              onClick={() => start.mutate()}
            >
              Start the test
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
