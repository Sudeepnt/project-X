/** Pictures on posts we can draw again, posts we could not confirm, and where pictures are pinned. */
import { useState } from "react";
import { FormSheet, Loaded, Section } from "@/components/kit";
import { Button, EmptyState, Field, Input, platformLabel, Select, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { gpath, useAction, useApi } from "@/lib/queries";
import { looksWeb, webAddress } from "./data";
import { channelsPath, contentPath } from "./links";
import { Go, Note, Pill } from "./parts";
import type { Account, Platform, PostIdea, SentPost, Version } from "./types";
import { DRAWN, versionWord } from "./words";

type Drawable = { idea: PostIdea; v: Version };

export function Pictures({ bid }: { bid: string }) {
  return (
    <>
      <Unsure bid={bid} />
      <Redraw bid={bid} />
      <Boards bid={bid} />
    </>
  );
}

function Thumb({ v }: { v: Version }) {
  const [broken, setBroken] = useState(false);
  const first = v.media[0];
  if (!first?.url || broken || first.kind === "video" || first.kind === "document")
    return (
      <span className="flex aspect-square w-full items-center justify-center rounded-xl bg-muted px-3 text-center text-[13px] text-muted-foreground">
        {!first?.url
          ? "No picture yet"
          : first.kind === "video"
            ? "A video"
            : first.kind === "document"
              ? "A document"
              : "Can't be shown"}
      </span>
    );
  return (
    <img
      src={first.url}
      alt={first.alt_text || "The picture of this post"}
      loading="lazy"
      onError={() => setBroken(true)}
      className="aspect-square w-full rounded-xl bg-muted object-contain ring-1 ring-border"
    />
  );
}

function Redraw({ bid }: { bid: string }) {
  const path = gpath(bid, "/content");
  const q = useApi<{ items: PostIdea[] }>(`${path}?limit=60&status_filter=draft,needs_review,approved,scheduled`);
  const [shown, setShown] = useState(8);
  const [open, setOpen] = useState<Drawable | null>(null);
  return (
    <Section
      title="Pictures on your posts"
      subtitle="We draw them in your brand's colours. Draw one again, for free, with other words on it."
    >
      <Loaded query={q}>
        {(d) => {
          const all = d.items.flatMap((idea) =>
            (idea.variants ?? [])
              .filter((v) => DRAWN.has(v.format) && !["published", "publishing"].includes(v.status))
              .map((v) => ({ idea, v })),
          );
          if (!all.length)
            return (
              <EmptyState
                title="No post needs a picture"
                body="Posts with a picture that are not out yet show here."
                action={
                  <p className="text-sm">
                    <Go to={contentPath(bid)}>Write a post</Go>
                  </p>
                }
              />
            );
          return (
            <>
              <ul className="grid grid-cols-2 gap-4 lg:grid-cols-4">
                {all.slice(0, shown).map((x) => (
                  <li key={x.v.id} className="flex min-w-0 flex-col gap-2">
                    <Thumb key={x.v.media[0]?.url ?? "none"} v={x.v} />
                    <div className="min-w-0 flex-1">
                      <p className="line-clamp-2 text-sm font-medium break-words">{x.idea.title}</p>
                      <p className="text-[13px] text-muted-foreground">
                        {x.v.platform_label}, {x.v.format_label.toLowerCase()}
                      </p>
                      <p className="mt-1">
                        <Pill word={versionWord(x.v.status)} />
                      </p>
                    </div>
                    <Button size="sm" className="self-start" onClick={() => setOpen(x)}>
                      {x.v.media.length ? "Draw it again" : "Draw a picture"}
                    </Button>
                  </li>
                ))}
              </ul>
              {all.length > shown ? (
                <p className="mt-4 text-center">
                  <Button variant="ghost" size="sm" onClick={() => setShown(shown + 8)}>
                    Show more
                  </Button>
                </p>
              ) : null}
            </>
          );
        }}
      </Loaded>
      <Draw bid={bid} x={open} onClose={() => setOpen(null)} />
    </Section>
  );
}

function Draw({ bid, x, onClose }: { bid: string; x: Drawable | null; onClose: () => void }) {
  const [own, setOwn] = useState(false);
  const [slides, setSlides] = useState([{ heading: "", body: "" }]);
  const many = x ? ["carousel", "doc_carousel"].includes(x.v.format) : false;
  const close = () => {
    setOwn(false);
    setSlides([{ heading: "", body: "" }]);
    onClose();
  };
  const draw = useAction(
    () =>
      api.post<Version>(gpath(bid, `/variants/${x?.v.id}/picture`), {
        slides: own ? slides.map((s) => ({ heading: s.heading.trim(), body: s.body.trim() })) : null,
      }),
    { invalidate: [gpath(bid, "/content")], success: "The new picture is on the post", onSuccess: close },
  );
  const set = (i: number, change: Partial<{ heading: string; body: string }>) =>
    setSlides(slides.map((s, n) => (n === i ? { ...s, ...change } : s)));
  return (
    <FormSheet
      open={!!x}
      onClose={close}
      title="Draw the picture"
      subtitle={x?.idea.title}
      submit="Draw it"
      pending={draw.isPending}
      disabled={own && slides.some((s) => !s.heading.trim())}
      onSubmit={() => draw.mutate()}
    >
      <Field label="Words on the picture">
        {(id) => (
          <Select id={id} value={own ? "own" : "post"} onChange={(e) => setOwn(e.target.value === "own")}>
            <option value="post">Take them from the post</option>
            <option value="own">I write them</option>
          </Select>
        )}
      </Field>
      {own
        ? slides.map((s, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: pictures are only added or removed at the end
            <div key={i} className="space-y-3 rounded-xl bg-muted p-4">
              <Field label={many ? `Picture ${i + 1}: large words` : "Large words"}>
                {(id) => (
                  <Input
                    id={id}
                    maxLength={160}
                    value={s.heading}
                    onChange={(e) => set(i, { heading: e.target.value })}
                  />
                )}
              </Field>
              <Field label="Small words">
                {(id) => (
                  <Textarea
                    id={id}
                    className="min-h-16"
                    maxLength={280}
                    value={s.body}
                    onChange={(e) => set(i, { body: e.target.value })}
                  />
                )}
              </Field>
            </div>
          ))
        : null}
      {own && many ? (
        <div className="flex gap-2">
          <Button
            size="sm"
            disabled={slides.length >= 8}
            onClick={() => setSlides([...slides, { heading: "", body: "" }])}
          >
            Add a picture
          </Button>
          {slides.length > 1 ? (
            <Button size="sm" variant="ghost" onClick={() => setSlides(slides.slice(0, -1))}>
              Remove the last
            </Button>
          ) : null}
        </div>
      ) : null}
      <Note>The new picture takes the place of the one on the post now.</Note>
    </FormSheet>
  );
}

/** The platform never told us if a post went out. A person looks, and tells us. */
function Unsure({ bid }: { bid: string }) {
  const path = gpath(bid, "/posts");
  const q = useApi<{ items: SentPost[] }>(`${path}?status_filter=failed&limit=100`);
  const [live, setLive] = useState<SentPost | null>(null);
  const [url, setUrl] = useState("");
  const yes = useAction(
    () => api.post(`${path}/${live?.id}/live`, { url: webAddress(url).replace(/^http:/i, "https:") || null }),
    { invalidate: [path], success: "Marked as live", onSuccess: () => setLive(null) },
  );
  const again = useAction((id: string) => api.post(`${path}/${id}/retry`), {
    invalidate: [path],
    success: "Posting it again now",
  });
  const unsure = (q.data?.items ?? []).filter((p) => p.outcome_unknown);
  if (!unsure.length) return null;
  const bad = url.trim() !== "" && !looksWeb(webAddress(url));
  return (
    <Section
      title="Did these go out?"
      subtitle="The connection dropped while posting. Look at your account, then tell us."
    >
      <ul className="divide-y divide-border">
        {unsure.map((p) => (
          <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
            <span className="min-w-0">
              <span className="font-medium">{platformLabel(p.platform)}</span>
              <span className="block text-muted-foreground">Planned for {formatDateTime(p.scheduled_at)}</span>
            </span>
            <span className="flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="primary"
                onClick={() => {
                  setUrl("");
                  setLive(p);
                }}
              >
                Yes, it is there
              </Button>
              <Button
                size="sm"
                loading={again.isPending && again.variables === p.id}
                onClick={async () =>
                  (await ask({
                    title: "Post it again?",
                    body: "Only do this if you looked and it is not on your account. Otherwise it would show twice.",
                    confirmLabel: "Post it again",
                  })) && again.mutate(p.id)
                }
              >
                No, post it again
              </Button>
            </span>
          </li>
        ))}
      </ul>
      <FormSheet
        open={!!live}
        onClose={() => setLive(null)}
        title="It is there"
        submit="Mark as live"
        pending={yes.isPending}
        disabled={bad}
        onSubmit={() => yes.mutate()}
      >
        <Field
          label="Link to the post"
          hint="If you have it, so we can follow how it does. You can leave it empty."
          error={bad ? "This does not look like a web address." : null}
        >
          {(id) => <Input id={id} maxLength={580} value={url} onChange={(e) => setUrl(e.target.value)} />}
        </Field>
      </FormSheet>
    </Section>
  );
}

/** Only accounts that let you pick a place: Pinterest boards today. Hidden when there is none. */
function Boards({ bid }: { bid: string }) {
  const q = useApi<{ platforms: Platform[] }>(gpath(bid, "/channels"));
  const accounts = (q.data?.platforms ?? [])
    .filter((p) => p.key === "pinterest")
    .flatMap((p) => p.accounts)
    .filter((a) => a.status === "connected");
  if (!accounts.length) return null;
  return (
    <Section title="Where pictures are pinned" subtitle="Each account pins to one of its boards.">
      <div className="space-y-4">
        {accounts.map((a) => (
          <Board key={a.id} bid={bid} a={a} />
        ))}
      </div>
      <p className="mt-3 text-[13px] text-muted-foreground">
        <Go to={channelsPath(bid)}>All your accounts</Go>
      </p>
    </Section>
  );
}

function Board({ bid, a }: { bid: string; a: Account }) {
  const q = useApi<{ board_id?: { id: string; name: string }[] }>(gpath(bid, `/channels/accounts/${a.id}/choices`));
  const pick = useAction(
    (board: string) => api.patch(gpath(bid, `/channels/accounts/${a.id}`), { settings: { board_id: board } }),
    { invalidate: [gpath(bid, "/channels")], success: "Saved. New pictures go to this board." },
  );
  return (
    <Loaded query={q} rows={1}>
      {(d) =>
        d.board_id?.length ? (
          <Field label={a.name || a.handle || platformLabel(a.platform)}>
            {(id) => (
              <Select
                id={id}
                className="max-w-sm"
                value={String(a.settings.board_id ?? "")}
                disabled={pick.isPending}
                onChange={(e) => pick.mutate(e.target.value)}
              >
                <option value="" disabled>
                  Pick a board
                </option>
                {d.board_id?.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        ) : (
          <p className="text-sm text-foreground/80">This account has no boards yet. Make one there first.</p>
        )
      }
    </Loaded>
  );
}
