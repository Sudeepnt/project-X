/** Stories you already write elsewhere: a blog or podcast that is followed, or a few put in by hand, turned into posts. */
import { Plus, X } from "lucide-react";
import { useState } from "react";
import { FormSheet, Loaded, Section } from "@/components/kit";
import { Button, Field, Input, Textarea } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { gpath, useAction, useApi } from "@/lib/queries";
import { GoPath } from "./parts";

const MOST = 5;
const web = (typed: string) => {
  const t = typed.trim();
  return !t || /^https?:\/\//i.test(t) ? t : `https://${t}`;
};

export function ContentIn({ bid }: { bid: string }) {
  const meta = useApi<{ feeds: string[] }>(gpath(bid, "/content-meta"));
  const [adding, setAdding] = useState(false);
  return (
    <>
      <Section
        title="Stories you already write"
        subtitle="Each new story is turned into posts for your channels. The posts follow your usual approval rules."
        action={<Button onClick={() => setAdding(true)}>Add a story by hand</Button>}
      >
        <Loaded query={meta} rows={2}>
          {(d) => <Feeds bid={bid} feeds={d.feeds} />}
        </Loaded>
        <p className="mt-4 text-[13px] text-muted-foreground">
          The posts appear under <GoPath path={areaPath(bid, "content")}>Content</GoPath> a few minutes later.
        </p>
      </Section>
      {adding ? <StoryForm bid={bid} onClose={() => setAdding(false)} /> : null}
    </>
  );
}

function Feeds({ bid, feeds }: { bid: string; feeds: string[] }) {
  const [next, setNext] = useState("");
  const save = useAction((all: string[]) => api.put(gpath(bid, "/content/feeds"), { feeds: all }), {
    invalidate: [gpath(bid, "/content")],
    success: "Saved. New stories are looked for every hour.",
    onSuccess: () => setNext(""),
  });
  const add = web(next);
  return (
    <div className="space-y-4">
      {feeds.length ? (
        <ul className="divide-y divide-border rounded-xl ring-1 ring-border">
          {feeds.map((f) => (
            <li key={f} className="flex items-center gap-3 px-4 py-2.5 text-sm">
              <span className="min-w-0 flex-1 break-all">{f}</span>
              <Button
                variant="ghost"
                size="sm"
                aria-label={`Stop following ${f}`}
                disabled={save.isPending}
                onClick={() => save.mutate(feeds.filter((x) => x !== f))}
              >
                <X className="size-4" aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      {feeds.length < MOST ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (add && !feeds.includes(add)) save.mutate([...feeds, add]);
          }}
        >
          <Field
            label="Follow a blog or podcast of yours"
            hint="The address of its feed. For many blogs that is the blog's address with /feed at the end."
          >
            {(id) => (
              <div className="flex gap-2">
                <Input
                  id={id}
                  placeholder="https://blog.example.com/feed"
                  value={next}
                  onChange={(e) => setNext(e.target.value)}
                />
                <Button
                  type="submit"
                  icon={<Plus className="size-4" aria-hidden />}
                  disabled={!add.includes(".") || feeds.includes(add)}
                  loading={save.isPending}
                >
                  Follow
                </Button>
              </div>
            )}
          </Field>
        </form>
      ) : (
        <p className="text-[13px] text-muted-foreground">Five is the most. Stop following one to add another.</p>
      )}
    </div>
  );
}

function StoryForm({ bid, onClose }: { bid: string; onClose: () => void }) {
  const [f, setF] = useState({ title: "", summary: "", url: "", image: "" });
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const save = useAction(
    () =>
      api.post<{ created: number }>(gpath(bid, "/content/import"), {
        items: [
          {
            title: f.title.trim(),
            summary: f.summary.trim(),
            url: web(f.url) || null,
            image_url: web(f.image) || null,
          },
        ],
      }),
    {
      invalidate: [gpath(bid, "/content")],
      success: (r) => (r.created ? "Added. Posts are being made from it." : "You already added this story."),
      onSuccess: onClose,
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Add a story by hand"
      subtitle="Something you wrote or that was written about you. Posts are made from it for your channels."
      submit="Make posts from it"
      pending={save.isPending}
      disabled={!f.title.trim()}
      onSubmit={() => save.mutate()}
    >
      <Field label="Title">
        {(id) => <Input id={id} maxLength={300} value={f.title} onChange={(e) => set({ title: e.target.value })} />}
      </Field>
      <Field label="What it says, in short">
        {(id) => (
          <Textarea
            id={id}
            rows={5}
            maxLength={2000}
            value={f.summary}
            onChange={(e) => set({ summary: e.target.value })}
          />
        )}
      </Field>
      <Field label="Where people can read it" hint="You can leave this empty.">
        {(id) => <Input id={id} inputMode="url" value={f.url} onChange={(e) => set({ url: e.target.value })} />}
      </Field>
      <Field label="Address of a picture" hint="You can leave this empty.">
        {(id) => <Input id={id} inputMode="url" value={f.image} onChange={(e) => set({ image: e.target.value })} />}
      </Field>
    </FormSheet>
  );
}
