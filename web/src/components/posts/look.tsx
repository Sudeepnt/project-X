/**
 * About how a post will look where it goes: the picture first or the words first, where a long text is folded, a
 * thread as a chain of posts. Our own drawing, with no platform's logo or buttons, so it stays right when they
 * change their look.
 */
import { FileText, Play } from "lucide-react";
import { useState } from "react";
import { platformLabel } from "@/components/ui";
import { cn } from "@/lib/cn";
import type { PostFile } from "@/lib/types";
import { FOLD } from "./words";

const PICTURE_FIRST = new Set(["instagram", "tiktok", "pinterest", "youtube"]);
const MESSAGE = new Set(["telegram", "discord", "whatsapp"]);
const PAGE = new Set(["newsletter", "blog"]);

export interface LookProps {
  platform: string;
  /** Whose post it is: the account's name, else the business's. */
  name: string;
  handle?: string | null;
  title?: string | null;
  text: string;
  thread?: string[];
  media?: PostFile[];
  format?: string;
  /** What to say where the picture will be. */
  missing?: string;
}

export function PostFiles({ media, tall, rounded }: { media: PostFile[]; tall?: boolean; rounded?: boolean }) {
  const [at, setAt] = useState(0);
  const [broken, setBroken] = useState<string | null>(null);
  const m = media[Math.min(at, media.length - 1)];
  if (!m) return null;
  const src = m.url;
  return (
    <div className={cn("relative overflow-hidden bg-fill-2", rounded && "rounded-[14px] ring-1 ring-hairline")}>
      {m.kind === "video" && src ? (
        // biome-ignore lint/a11y/useMediaCaption: the client's own short video, shown before it is posted
        <video
          src={src}
          controls
          preload="metadata"
          className={cn("w-full bg-black", tall ? "max-h-96" : "max-h-72")}
        />
      ) : m.kind === "document" || !src || broken === src ? (
        <div className="flex h-36 flex-col items-center justify-center gap-2 text-[13px] text-muted">
          {m.kind === "video" ? <Play className="size-7" /> : <FileText className="size-7" />}
          {m.kind === "document" ? "A document to swipe through" : "The file can't be shown here"}
        </div>
      ) : (
        <img
          src={src}
          alt={m.alt_text || "The picture of this post"}
          onError={() => setBroken(src)}
          className={cn("mx-auto w-full object-contain", tall ? "max-h-96" : "max-h-72")}
        />
      )}
      {media.length > 1 ? (
        <div className="absolute inset-x-0 bottom-2 flex justify-center gap-1.5">
          {media.map((x, i) => (
            <button
              key={x.key ?? x.url ?? i}
              type="button"
              aria-label={`Picture ${i + 1} of ${media.length}`}
              aria-pressed={i === at}
              onClick={() => setAt(i)}
              className="flex size-5 items-center justify-center"
            >
              <span className={cn("size-2 rounded-full ring-1 ring-black/20", i === at ? "bg-accent" : "bg-white")} />
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

/** The words, folded where the platform folds them. */
function Words({ platform, text }: { platform: string; text: string }) {
  const [open, setOpen] = useState(false);
  const fold = FOLD[platform];
  const long = !!fold && text.length > fold + 20;
  const shown = long && !open ? `${text.slice(0, fold).trimEnd()}… ` : text;
  return (
    <p dir="auto" className="text-[14px] leading-relaxed break-words whitespace-pre-wrap">
      {shown}
      {long ? (
        <button type="button" onClick={() => setOpen(!open)} className="text-muted hover:text-accent">
          {open ? " less" : "more"}
        </button>
      ) : null}
    </p>
  );
}

function Face({ name, size = "size-9" }: { name: string; size?: string }) {
  return (
    <span
      aria-hidden
      className={cn("flex shrink-0 items-center justify-center rounded-full bg-fill text-[13px] font-semibold", size)}
    >
      {name.slice(0, 1).toUpperCase()}
    </span>
  );
}

export function PostLook({ platform, name, handle, title, text, thread = [], media = [], format, missing }: LookProps) {
  const who = (
    <div className="min-w-0 text-[14px] leading-tight">
      <span className="font-semibold break-words">{name}</span>
      {handle ? <span className="ms-1.5 text-muted">@{handle}</span> : null}
    </div>
  );
  const label = `How it looks on ${platformLabel(platform)}`;

  if (PAGE.has(platform))
    return (
      <section aria-label={label} className="rounded-[16px] bg-surface p-5 ring-1 ring-hairline">
        {title ? <h3 className="mb-2 text-[18px] font-semibold tracking-[-0.01em] break-words">{title}</h3> : null}
        <PostFiles media={media} rounded />
        <Words platform={platform} text={[text, ...thread].join("\n\n")} />
      </section>
    );
  if (MESSAGE.has(platform))
    return (
      <section aria-label={label} className="flex gap-2.5 rounded-[16px] bg-fill-2 p-4">
        <Face name={name} />
        <div className="min-w-0 flex-1 overflow-hidden rounded-[16px] rounded-tl-[4px] bg-surface ring-1 ring-hairline">
          <PostFiles media={media} />
          <div className="px-3.5 py-2.5">
            {who}
            <div className="mt-1">
              <Words platform={platform} text={[text, ...thread].join("\n\n")} />
            </div>
          </div>
        </div>
      </section>
    );
  if (PICTURE_FIRST.has(platform))
    return (
      <section aria-label={label} className="overflow-hidden rounded-[16px] bg-surface ring-1 ring-hairline">
        <div className="flex items-center gap-2.5 px-4 py-3">
          <Face name={name} />
          {who}
        </div>
        {media.length ? (
          <PostFiles media={media} tall />
        ) : (
          <div className="flex h-40 items-center justify-center bg-fill-2 px-4 text-center text-[13px] text-muted">
            {missing ??
              (format === "long_video" || format === "vertical_video" ? "Your video goes here" : "A picture goes here")}
          </div>
        )}
        <div className="space-y-1 px-4 py-3">
          {title && (platform === "youtube" || platform === "pinterest") ? (
            <p className="text-[15px] font-semibold break-words">{title}</p>
          ) : null}
          <Words platform={platform} text={[text, ...thread].join("\n\n")} />
        </div>
      </section>
    );
  const parts = [text, ...thread];
  return (
    <section aria-label={label} className="rounded-[16px] bg-surface px-4 py-4 ring-1 ring-hairline">
      <ol>
        {parts.map((part, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: the parts of a thread only have their place
          <li key={i} className="flex gap-2.5">
            <div className="flex flex-col items-center">
              <Face name={name} />
              {i < parts.length - 1 ? <span aria-hidden className="my-1 w-0.5 flex-1 rounded bg-fill" /> : null}
            </div>
            <div className={cn("min-w-0 flex-1", i < parts.length - 1 && "pb-4")}>
              {who}
              <div className="mt-1">
                <Words platform={platform} text={part} />
              </div>
              {i === 0 && media.length ? (
                <div className="mt-2.5">
                  <PostFiles media={media} rounded />
                </div>
              ) : null}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
