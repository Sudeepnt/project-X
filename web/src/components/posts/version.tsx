/** One platform's version of a post: how it looks, its words and files, posting it by hand, and what became of it. */
import { ArrowDownToLine, Copy, ExternalLink, FlaskConical, ImagePlus, PenLine, RotateCcw, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { ChecksList } from "@/components/decision";
import { MediaPicker } from "@/components/media";
import { aiLabelText, Badge, Button, Field, Input, Switch, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTime, formatNumber } from "@/lib/format";
import { bpath, gpath, useAction } from "@/lib/queries";
import type { PlatformInfo, Post, PostFile, Variant } from "@/lib/types";
import { touches } from "./data";
import { PostLook } from "./look";
import { postState, textLength } from "./words";

export interface Draft {
  text: string;
  title: string;
  thread: string[];
}
export const draftOf = (v: Variant): Draft => ({ text: v.text, title: v.title ?? "", thread: v.thread });
export const changed = (v: Variant, d: Draft | undefined) =>
  !!d && (d.text !== v.text || d.title !== (v.title ?? "") || d.thread.join("\0") !== v.thread.join("\0"));

const TITLED = new Set(["youtube", "pinterest", "newsletter", "blog", "reddit"]);
const webAddress = (s: string) => `https://${s.trim().replace(/^https?:\/\//i, "")}`;

function Counted({ platform, limit, text }: { platform: string; limit?: number; text: string }) {
  const n = textLength(platform, text);
  const over = !!limit && n > limit;
  return (
    <span className={cn("text-xs tabular", over ? "font-medium text-destructive" : "text-muted-foreground")}>
      {over ? `${formatNumber(n - limit)} too long · ` : ""}
      {formatNumber(n)}
      {limit && limit < 100_000 ? ` of ${formatNumber(limit)}` : ""}
    </span>
  );
}

export function Version({
  bid,
  v,
  platform,
  face,
  post,
  handCard,
  editable,
  draft,
  setDraft,
  shared,
  onTest,
}: {
  bid: string;
  v: Variant;
  platform?: PlatformInfo;
  face: { name: string; handle: string | null };
  post?: Post;
  handCard?: string;
  editable: boolean;
  /** Words changed here and not saved yet. */
  draft?: Draft;
  setDraft: (d: Draft | undefined) => void;
  /** The same words go out in other places too: whether a change here changes them there. */
  shared?: { labels: string; on: boolean; set: (on: boolean) => void };
  onTest?: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [picking, setPicking] = useState(false);
  const d = draft ?? draftOf(v);
  const set = (patch: Partial<Draft>) => setDraft({ ...d, ...patch });
  const can = editable && v.status !== "published";
  const media = useAction(
    (files: PostFile[]) =>
      api.patch(gpath(bid, `/variants/${v.id}`), {
        media: files.map(({ key, url, kind, alt_text }) => ({ key, url: key ? undefined : url, kind, alt_text })),
      }),
    { invalidate: touches(bid), success: "Saved" },
  );
  const issues = v.spec.specs?.issues.length ? v.spec.specs : null;
  const label = aiLabelText(v.spec.ai_label);

  return (
    <div className="space-y-3">
      {post ? <Sent bid={bid} post={post} can={editable} /> : null}
      <PostLook
        platform={v.platform}
        format={v.format}
        name={face.name}
        handle={face.handle}
        title={d.title}
        text={d.text}
        thread={d.thread}
        media={v.media}
      />
      {issues ? <ChecksList checks={{ specs: issues }} /> : null}
      {handCard && !post ? <ByHand bid={bid} v={v} card={handCard} can={editable} /> : null}
      {can ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" icon={<PenLine className="size-3.5" />} onClick={() => setEditing(!editing)}>
            {editing ? "Close the words" : "Change the words"}
          </Button>
          {v.media.length < 10 ? (
            <Button size="sm" icon={<ImagePlus className="size-3.5" />} onClick={() => setPicking(true)}>
              Add a picture or video
            </Button>
          ) : null}
          {onTest ? (
            <Button size="sm" variant="ghost" icon={<FlaskConical className="size-3.5" />} onClick={onTest}>
              Test two versions
            </Button>
          ) : null}
        </div>
      ) : null}
      {can && editing ? (
        <div className="space-y-3 rounded-2xl bg-muted p-3">
          {TITLED.has(v.platform) ? (
            <Field label="Title">
              {(id) => <Input id={id} value={d.title} onChange={(e) => set({ title: e.target.value })} />}
            </Field>
          ) : null}
          {shared ? (
            <div className="flex items-center justify-between gap-3 text-[13px]">
              <span>Change it on {shared.labels} too</span>
              <Switch checked={shared.on} onCheckedChange={shared.set} label={`Change it on ${shared.labels} too`} />
            </div>
          ) : null}
          {[d.text, ...d.thread].map((part, i, all) => {
            const name = all.length > 1 ? `Post ${i + 1} of ${all.length}` : "The words";
            const put = (value: string) =>
              i === 0 ? set({ text: value }) : set({ thread: d.thread.map((t, j) => (j === i - 1 ? value : t)) });
            return (
              // biome-ignore lint/suspicious/noArrayIndexKey: the parts of a thread only have their place
              <Field key={i} label={name}>
                {(id) => (
                  <>
                    <Textarea id={id} rows={i ? 3 : 6} value={part} onChange={(e) => put(e.target.value)} />
                    <span className="flex items-center justify-between">
                      <Counted platform={v.platform} limit={platform?.text_limit} text={part} />
                      {i ? (
                        <button
                          type="button"
                          onClick={() => set({ thread: d.thread.filter((_, j) => j !== i - 1) })}
                          className="text-[13px] text-muted-foreground hover:text-destructive"
                        >
                          Remove this part
                        </button>
                      ) : null}
                    </span>
                  </>
                )}
              </Field>
            );
          })}
          {d.thread.length ? (
            <Button size="sm" variant="ghost" onClick={() => set({ thread: [...d.thread, ""] })}>
              Add a part
            </Button>
          ) : null}
        </div>
      ) : null}
      {can && v.media.length ? (
        <ul className="flex flex-wrap gap-2">
          {v.media.map((m, i) => (
            <li key={m.key ?? m.url ?? i} className="flex items-center gap-2 rounded-full bg-muted py-1 ps-3 pe-1">
              <span className="text-[13px]">
                {m.kind === "video" ? "Video" : m.kind === "document" ? "Document" : "Picture"}
                {v.media.length > 1 ? ` ${i + 1}` : ""}
              </span>
              <button
                type="button"
                aria-label={`Remove ${m.kind === "video" ? "the video" : `picture ${i + 1}`}`}
                disabled={media.isPending}
                onClick={() => media.mutate(v.media.filter((_, j) => j !== i))}
                className="rounded-full p-1.5 text-muted-foreground hover:text-destructive"
              >
                <Trash2 className="size-3.5" />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {label ? <p className="text-xs text-muted-foreground">{label}</p> : null}
      <MediaPicker
        bid={bid}
        open={picking}
        setOpen={setPicking}
        onPick={(a) =>
          media.mutate([
            ...v.media.filter((m) => m.key !== a.storage_key),
            { key: a.storage_key, kind: a.kind, alt_text: a.alt_text },
          ])
        }
      />
    </div>
  );
}

/** We can't post there for them: the words to copy, the files to save, and one button when it is done. */
function ByHand({ bid, v, card, can }: { bid: string; v: Variant; card: string; can: boolean }) {
  const [url, setUrl] = useState("");
  const done = useAction(
    () => api.post(bpath(bid, `/decisions/${card}/approve`), { result: url.trim() ? { url: webAddress(url) } : null }),
    { invalidate: touches(bid), success: "Noted. We count it from now on." },
  );
  const words = [v.title && TITLED.has(v.platform) ? v.title : "", v.text, ...v.thread].filter(Boolean).join("\n\n");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(words);
      toast.success("Copied");
    } catch {
      toast.error("Your browser didn't let us copy. Select the words and copy them yourself.");
    }
  };
  if (v.status === "needs_media")
    return (
      <p className="rounded-xl bg-warning/12 px-4 py-3 text-[13px]">
        {v.platform_label} needs a picture or a video for this one. Add it, and we ask for your yes.
      </p>
    );
  return (
    <div className="space-y-3 rounded-2xl bg-warning/12 p-4">
      <p className="text-sm font-medium">Post this one on {v.platform_label} yourself</p>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" icon={<Copy className="size-3.5" />} onClick={copy}>
          Copy the words
        </Button>
        {v.media.map((m, i) =>
          m.url ? (
            <a
              key={m.key ?? m.url}
              href={m.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex h-8 items-center gap-1.5 rounded-full bg-card px-3 text-[13px] font-medium ring-1 ring-border"
            >
              <ArrowDownToLine className="size-3.5" />
              {m.kind === "video" ? "Get the video" : `Get the picture${v.media.length > 1 ? ` ${i + 1}` : ""}`}
            </a>
          ) : null,
        )}
      </div>
      {can ? (
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Link to it, if you have one" className="min-w-52 flex-1">
            {(id) => (
              <Input
                id={id}
                inputMode="url"
                placeholder="https://"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
            )}
          </Field>
          <Button variant="primary" loading={done.isPending} onClick={() => done.mutate()}>
            I posted it
          </Button>
        </div>
      ) : null}
    </div>
  );
}

/** What became of it on the platform, and what a person can still do about it. */
function Sent({ bid, post: p, can }: { bid: string; post: Post; can: boolean }) {
  const [url, setUrl] = useState("");
  const path = gpath(bid, `/posts/${p.id}`);
  const inv = { invalidate: touches(bid) };
  const again = useAction(() => api.post(`${path}/retry`), { ...inv, success: "Trying again now" });
  const live = useAction(() => api.post(`${path}/live`, { url: url.trim() ? webAddress(url) : null }), {
    ...inv,
    success: "Marked as posted",
  });
  const down = useAction((gone: boolean) => api.post(`${path}/take-down`, { gone }), {
    ...inv,
    success: p.status === "published" ? "On it" : "Stopped",
  });
  const s = postState(p);
  const m = p.metrics;
  const counts = Object.keys(m).length > 0;
  const refused = p.take_down && p.take_down !== "asked" ? p.take_down : null;
  return (
    <div className="space-y-2.5 rounded-2xl bg-muted p-4 text-[13px]">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={s.tone}>{s.word}</Badge>
        <span className="text-muted-foreground">{formatDateTime(p.published_at ?? p.scheduled_at)}</span>
        {p.url && p.status === "published" ? (
          <a
            href={p.url}
            target="_blank"
            rel="noreferrer"
            className="ms-auto inline-flex items-center gap-1 text-link hover:underline"
          >
            See it there <ExternalLink className="size-3.5" />
          </a>
        ) : null}
      </div>
      {p.status === "published" && counts ? (
        <p className="text-foreground/80 tabular">
          Seen by {formatNumber(m.reach ?? 0)} · {formatNumber(m.engagements ?? 0)} likes, comments and shares ·{" "}
          {formatNumber(m.clicks ?? 0)} clicks
        </p>
      ) : null}
      {p.last_error && p.status === "failed" ? <p className="break-words text-destructive">{p.last_error}</p> : null}
      {p.take_down === "asked" && p.status === "published" ? (
        <p className="text-muted-foreground">We are deleting it on the platform now.</p>
      ) : null}
      {refused && p.status === "published" ? (
        <p className="break-words text-destructive">{refused} Delete it there yourself, then tell us.</p>
      ) : null}
      {!can ? null : p.outcome_unknown ? (
        <div className="space-y-3">
          <Field label="Link to it, if you have one">
            {(id) => (
              <Input
                id={id}
                inputMode="url"
                placeholder="https://"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
            )}
          </Field>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="primary" loading={live.isPending} onClick={() => live.mutate()}>
              Yes, it is there
            </Button>
            <Button size="sm" loading={again.isPending} onClick={() => again.mutate()}>
              No, post it again
            </Button>
          </div>
        </div>
      ) : p.status === "failed" ? (
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="primary"
            icon={<RotateCcw className="size-3.5" />}
            loading={again.isPending}
            onClick={() => again.mutate()}
          >
            Try again
          </Button>
          <Button size="sm" variant="ghost" loading={down.isPending} onClick={() => down.mutate(false)}>
            Leave it out
          </Button>
        </div>
      ) : p.status === "queued" ? (
        <Button size="sm" variant="ghost" loading={down.isPending} onClick={() => down.mutate(false)}>
          Don't post here
        </Button>
      ) : p.status === "published" && p.take_down !== "asked" ? (
        <div className="flex flex-wrap gap-2">
          {p.account_id && !refused ? (
            <Button
              size="sm"
              variant="ghost"
              loading={down.isPending}
              onClick={async () =>
                (await ask({
                  title: "Delete this post?",
                  body: "We ask the platform to delete it. Likes and comments on it go too.",
                  confirmLabel: "Delete it there",
                  destructive: true,
                })) && down.mutate(false)
              }
            >
              Take it down
            </Button>
          ) : (
            <Button size="sm" variant="ghost" loading={down.isPending} onClick={() => down.mutate(true)}>
              I deleted it there
            </Button>
          )}
        </div>
      ) : null}
    </div>
  );
}
