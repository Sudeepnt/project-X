/** Write a post: their own words sent as they are, or an idea we write from. The next screen shows the result. */
import { ImagePlus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { type Asset, MediaPicker } from "@/components/media";
import {
  Button,
  Dialog,
  DialogContent,
  Field,
  Input,
  PlatformMark,
  Segmented,
  Select,
  Skeleton,
  Textarea,
} from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatNumber } from "@/lib/format";
import { Link } from "@/lib/nav";
import { gpath, useAction, useApi } from "@/lib/queries";
import type { Campaign, ContentItem, PlatformInfo } from "@/lib/types";
import { touches, useChannels, useFaces } from "./data";
import { PostLook } from "./look";
import { tomorrowMorning, WhenBox } from "./when";
import { lengthNote, needsPicture, takesFiles } from "./words";

type Kind = "text" | "image" | "carousel" | "short_video";
const KINDS: { value: Kind; label: string }[] = [
  { value: "text", label: "Words" },
  { value: "image", label: "A picture" },
  { value: "carousel", label: "Several pictures" },
  { value: "short_video", label: "Short video" },
];
/** Whether a platform takes the kind of post we would draw. Mirrors the server, which has the last word. */
const DRAWN: Record<Kind, string[]> = {
  text: [
    "text_post",
    "channel_post",
    "discussion_question",
    "newsletter_blurb",
    "article",
    "feed_image",
    "photo_post",
    "pin",
  ],
  image: ["feed_image", "photo_post", "pin", "text_post", "channel_post", "newsletter_blurb", "article"],
  carousel: ["carousel", "doc_carousel", "feed_image", "photo_post", "pin", "text_post", "channel_post"],
  short_video: ["vertical_video"],
};

const remembered = (bid: string): string[] | null => {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(`px-post-to:${bid}`) ?? "null");
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : null;
  } catch {
    return null;
  }
};
const remember = (bid: string, keys: string[]) => {
  try {
    localStorage.setItem(`px-post-to:${bid}`, JSON.stringify(keys));
  } catch {
    // private browsing: they pick again next time
  }
};

const BLANK = {
  words: "",
  idea: "",
  kind: "text" as Kind,
  title: "",
  intent: "value" as "value" | "ask",
  campaign: "",
};

export function WritePost({
  bid,
  open,
  onClose,
  onMade,
}: {
  bid: string;
  open: boolean;
  onClose: () => void;
  onMade: (id: string) => void;
}) {
  const { data: channels } = useChannels(bid);
  const { faceOf } = useFaces(bid);
  const { data: campaigns } = useApi<{ items: Campaign[] }>(open ? gpath(bid, "/campaigns") : null);
  const [mine, setMine] = useState(true);
  const [f, setF] = useState(BLANK);
  const [files, setFiles] = useState<Asset[]>([]);
  const [picking, setPicking] = useState(false);
  const [to, setTo] = useState<string[] | null>(null);
  const [more, setMore] = useState(false);
  const [timed, setTimed] = useState(false);
  const [when, setWhen] = useState(tomorrowMorning());
  const [look, setLook] = useState<string | null>(null);
  const set = (patch: Partial<typeof BLANK>) => setF({ ...f, ...patch });

  const platforms = channels?.platforms ?? [];
  const connected = platforms.filter((p) => p.posts_to);
  // The first time: every social account that is connected. After that, what they picked last.
  useEffect(() => {
    if (!open || to || !channels) return;
    const ready = channels.platforms.filter((p) => p.posts_to);
    const last = remembered(bid)?.filter((k) => channels.platforms.some((p) => p.key === k));
    setTo(last?.length ? last : ready.filter((p) => p.kind === "social").map((p) => p.key));
  }, [open, to, channels, bid]);

  const takes = (p: PlatformInfo) =>
    files.length
      ? takesFiles(
          p,
          files.map((a) => ({ kind: a.kind })),
        )
      : mine
        ? DRAWN.text.some((x) => p.formats.some((y) => y.key === x))
        : DRAWN[f.kind].some((x) => p.formats.some((y) => y.key === x));
  const picked = platforms.filter((p) => to?.includes(p.key));
  const going = picked.filter(takes);
  const refused = picked.filter((p) => !takes(p));
  const notes = mine ? going.map((p) => lengthNote(p, f.words)).filter((n): n is string => !!n) : [];
  const drawn = mine && !files.length ? going.filter(needsPicture) : [];
  const said = mine ? f.words.trim() : f.idea.trim() || f.title.trim();
  const late = timed && (!when || new Date(when).getTime() < Date.now() - 60_000);
  const shown = going.find((p) => p.key === look) ?? going[0];

  const make = useAction(
    () =>
      api.post<ContentItem & { left_out: string[] }>(gpath(bid, "/content"), {
        ...(mine ? { words: f.words } : { idea: f.idea, kind: f.kind }),
        title: f.title,
        intent: f.intent,
        campaign_id: f.campaign || null,
        platforms: going.map((p) => p.key),
        planned_for: new Date(timed ? when : Date.now()).toISOString(),
        media: files.map((a) => ({ key: a.storage_key, kind: a.kind, alt_text: a.alt_text })),
      }),
    {
      invalidate: touches(bid),
      onSuccess: (r) => {
        remember(
          bid,
          picked.map((p) => p.key),
        );
        setF(BLANK);
        setFiles([]);
        setTimed(false);
        onMade(r.id);
      },
    },
  );

  const chip = (p: PlatformInfo) => {
    const on = !!to?.includes(p.key);
    return (
      <button
        key={p.key}
        type="button"
        aria-pressed={on}
        onClick={() => setTo(on ? (to ?? []).filter((x) => x !== p.key) : [...(to ?? []), p.key])}
        className={cn(
          "flex items-center gap-2 rounded-full py-1 ps-1 pe-3 text-[13px] ring-1",
          on ? "bg-accent ring-ring" : "ring-border text-foreground/80 hover:bg-muted",
          on && !takes(p) && "opacity-60",
        )}
      >
        <PlatformMark platform={p.key} size={20} />
        {p.label}
      </button>
    );
  };
  const rest = platforms.filter((p) => !p.posts_to);
  const all = more || !connected.length;

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        title="Write a post"
        description="You see it before it goes anywhere. Nothing is posted until you say yes."
        className="max-w-4xl"
        wide
      >
        <form
          className="grid gap-6 md:grid-cols-[minmax(0,1fr)_20rem]"
          onSubmit={(e) => {
            e.preventDefault();
            if (said && going.length && !late && !make.isPending) make.mutate();
          }}
        >
          <div className="min-w-0 space-y-5">
            <Segmented
              value={mine ? "mine" : "ai"}
              onChange={(v) => setMine(v === "mine")}
              options={[
                { value: "mine", label: "I write it" },
                { value: "ai", label: "AI writes it" },
              ]}
            />
            {mine ? (
              <Field label="Your words" hint="Posted exactly as you write them.">
                {(id) => (
                  <Textarea
                    id={id}
                    rows={5}
                    dir="auto"
                    placeholder="What do you want to say?"
                    value={f.words}
                    onChange={(e) => set({ words: e.target.value })}
                  />
                )}
              </Field>
            ) : (
              <>
                <Field label="What is it about?" hint="A line is enough. We write it in your voice, for each platform.">
                  {(id) => (
                    <Textarea
                      id={id}
                      rows={4}
                      dir="auto"
                      placeholder="We open on Sundays from next week"
                      value={f.idea}
                      onChange={(e) => set({ idea: e.target.value })}
                    />
                  )}
                </Field>
                {files.length ? null : (
                  <Field label="What should it have?">
                    {() => <Segmented size="sm" value={f.kind} onChange={(v) => set({ kind: v })} options={KINDS} />}
                  </Field>
                )}
              </>
            )}

            <div className="space-y-2">
              {files.length ? (
                <ul className="flex flex-wrap gap-2">
                  {files.map((a, i) => (
                    <li key={a.storage_key} className="relative size-20 overflow-hidden rounded-xl ring-1 ring-border">
                      {a.kind === "image" ? (
                        <img src={a.url} alt={a.alt_text ?? a.name} className="size-full object-cover" />
                      ) : (
                        <span className="flex size-full items-center justify-center bg-muted text-xs text-muted-foreground">
                          {a.kind === "video" ? "Video" : "Document"}
                        </span>
                      )}
                      <button
                        type="button"
                        aria-label={`Remove ${a.name}`}
                        onClick={() => setFiles(files.filter((_, j) => j !== i))}
                        className="absolute end-1 top-1 rounded-full bg-black/60 p-1.5 text-white"
                      >
                        <Trash2 className="size-3.5" />
                      </button>
                    </li>
                  ))}
                </ul>
              ) : null}
              {files.length < 10 ? (
                <Button
                  type="button"
                  size="sm"
                  icon={<ImagePlus className="size-3.5" />}
                  onClick={() => setPicking(true)}
                >
                  {files.length ? "Add another" : "Add your own picture or video"}
                </Button>
              ) : null}
            </div>

            <div>
              <div className="mb-2 text-[13px] font-medium text-foreground/80">Where</div>
              <div className="flex flex-wrap gap-2">
                {channels ? null : <Skeleton className="h-8 w-56" />}
                {connected.map(chip)}
                {rest.filter((p) => all || to?.includes(p.key)).map(chip)}
                {rest.length && !all ? (
                  <button
                    type="button"
                    onClick={() => setMore(true)}
                    className="rounded-full px-3 py-1 text-[13px] text-muted-foreground hover:text-link"
                  >
                    Other places
                  </button>
                ) : null}
              </div>
              {channels && !connected.length ? (
                <p className="mt-2 text-[13px] text-muted-foreground">
                  No account is connected yet.{" "}
                  <Link to={`/b/${bid}/channels` as never} className="text-link hover:underline">
                    Connect one
                  </Link>
                  , or pick a place and post it there yourself.
                </p>
              ) : null}
              <ul className="mt-2 space-y-1 text-[13px]" aria-live="polite">
                {refused.length ? (
                  <li className="text-warning">
                    {refused.map((p) => p.label).join(", ")} can't take this.{" "}
                    {refused.every((p) => takesFiles(p, [{ kind: "video" }])) ? "Add a video" : "Add a picture"} to post
                    there.
                  </li>
                ) : null}
                {going.some((p) => !p.posts_to) && channels ? (
                  <li className="text-muted-foreground">
                    {going
                      .filter((p) => !p.posts_to)
                      .map((p) => p.label)
                      .join(", ")}
                    : we get it ready and you post it yourself.
                  </li>
                ) : null}
                {drawn.length && said ? (
                  <li className="text-muted-foreground">
                    {drawn.map((p) => p.label).join(", ")}: it needs a picture there, so we draw one from your words.
                  </li>
                ) : null}
                {notes.map((n) => (
                  <li key={n} className={n.includes("too long.") ? "text-destructive" : "text-muted-foreground"}>
                    {n}
                  </li>
                ))}
              </ul>
            </div>

            <Field label="When">
              {(id) => (
                <div className="space-y-2.5">
                  <Segmented
                    size="sm"
                    value={timed ? "timed" : "now"}
                    onChange={(v) => setTimed(v === "timed")}
                    options={[
                      { value: "now", label: "As soon as I say yes" },
                      { value: "timed", label: "Pick a time" },
                    ]}
                  />
                  {timed ? <WhenBox id={id} value={when} onChange={setWhen} /> : null}
                  {late ? (
                    <p className="text-[13px] text-destructive">That time has passed. Pick a later one.</p>
                  ) : null}
                </div>
              )}
            </Field>

            <details>
              <summary className="cursor-pointer text-[13px] text-muted-foreground select-none hover:text-foreground">
                More choices
              </summary>
              <div className="mt-3 grid gap-4 sm:grid-cols-2">
                <Field label="A name for it" hint="Only you see it. It is the title where a platform wants one.">
                  {(id) => <Input id={id} value={f.title} onChange={(e) => set({ title: e.target.value })} />}
                </Field>
                <Field label="Campaign">
                  {(id) => (
                    <Select id={id} value={f.campaign} onChange={(e) => set({ campaign: e.target.value })}>
                      <option value="">None</option>
                      {campaigns?.items
                        .filter((c) => c.status === "active")
                        .map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name}
                          </option>
                        ))}
                    </Select>
                  )}
                </Field>
                <Field label="What it does">
                  {() => (
                    <Segmented
                      size="sm"
                      value={f.intent}
                      onChange={(v) => set({ intent: v })}
                      options={[
                        { value: "value", label: "Helps people" },
                        { value: "ask", label: "Asks them to buy" },
                      ]}
                    />
                  )}
                </Field>
              </div>
            </details>
          </div>

          <aside className="min-w-0 space-y-3">
            <div className="text-[13px] font-medium text-foreground/80">How it looks</div>
            {mine && shown ? (
              <>
                {going.length > 1 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {going.map((p) => (
                      <button
                        key={p.key}
                        type="button"
                        aria-label={`Show ${p.label}`}
                        aria-pressed={p.key === shown.key}
                        onClick={() => setLook(p.key)}
                        className={cn("rounded-md p-0.5", p.key === shown.key && "ring-2 ring-ring")}
                      >
                        <PlatformMark platform={p.key} size={24} />
                      </button>
                    ))}
                  </div>
                ) : null}
                <PostLook
                  platform={shown.key}
                  {...faceOf({ platform: shown.key, account_id: null })}
                  title={f.title}
                  text={f.words || "Your words show here."}
                  media={files}
                  missing={drawn.includes(shown) ? "We draw a picture from your words" : undefined}
                />
              </>
            ) : (
              <p className="rounded-2xl bg-muted px-4 py-10 text-center text-[13px] text-muted-foreground">
                {mine ? "Pick where it goes to see it." : "You see it as soon as it is written."}
              </p>
            )}
          </aside>

          <div className="sticky -bottom-6 z-10 -mx-6 -mb-6 flex items-center justify-end gap-3 bg-popover px-6 py-4 shadow-[inset_0_1px_0_var(--border)] md:col-span-2">
            <span className="me-auto text-[13px] text-muted-foreground">
              {going.length
                ? `${formatNumber(going.length)} ${going.length === 1 ? "place" : "places"}`
                : "Pick a place"}
            </span>
            <Button
              type="submit"
              variant="primary"
              loading={make.isPending}
              disabled={!said || !going.length || late || notes.some((n) => n.includes("too long."))}
            >
              {mine ? "Next: check it" : "Write it"}
            </Button>
          </div>
        </form>
        <MediaPicker
          bid={bid}
          open={picking}
          setOpen={setPicking}
          onPick={(a) => setFiles((now) => [...now.filter((x) => x.storage_key !== a.storage_key), a])}
        />
      </DialogContent>
    </Dialog>
  );
}
