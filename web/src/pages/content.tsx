import { useNavigate, useSearch } from "@tanstack/react-router";
import { PenLine, Plus, Shuffle } from "lucide-react";
import { useState } from "react";
import { AssetGrid } from "@/components/media";
import { PostCalendar, PostRow } from "@/components/posts/calendar";
import { PostSheet } from "@/components/posts/sheet";
import { WritePost } from "@/components/posts/write";
import {
  Button,
  Card,
  Dialog,
  DialogContent,
  EmptyState,
  Field,
  Input,
  PageHeader,
  Segmented,
  Textarea,
} from "@/components/ui";
import { api } from "@/lib/api";
import { gpath, useAction, useApi, useBid } from "@/lib/queries";
import type { ContentItem } from "@/lib/types";
import { LoadError, Loading } from "./system";

const EMPTY: Record<string, [string, string]> = {
  needs_review: ["Nothing needs you", "Posts that wait for your yes, or that could not go out, show here."],
  published: ["Nothing is posted yet", "Once a post is out, you see it here with its numbers."],
};

function PostList({ bid, view, onOpen }: { bid: string; view: string; onOpen: (id: string) => void }) {
  const [limit, setLimit] = useState(50);
  const filter = view === "needs_review" ? "&needs_you=true" : view === "all" ? "" : `&status_filter=${view}`;
  const { data, isLoading, error, isFetching } = useApi<{ items: ContentItem[]; more: boolean }>(
    gpath(bid, `/content?limit=${limit}${filter}`),
    { refetchInterval: (d) => (d?.items.some((i) => i.state === "writing") ? 3_000 : 60_000) },
  );
  if (isLoading) return <Loading />;
  if (error) return <LoadError error={error} />;
  const [title, body] = EMPTY[view] ?? ["No posts yet", "Write one, or start a campaign and we plan them for you."];
  if (!data?.items.length)
    return (
      <Card>
        <EmptyState icon={<PenLine className="size-6" />} title={title} body={body} />
      </Card>
    );
  return (
    <>
      <Card className="divide-y divide-[var(--hairline)] overflow-hidden">
        {data.items.map((it) => (
          <PostRow key={it.id} item={it} onOpen={() => onOpen(it.id)} />
        ))}
      </Card>
      {data.more && limit < 500 ? (
        <div className="mt-4 flex justify-center">
          <Button loading={isFetching} onClick={() => setLimit(limit + 100)}>
            Show more
          </Button>
        </div>
      ) : null}
    </>
  );
}

function Repurpose({ bid, open, setOpen }: { bid: string; open: boolean; setOpen: (o: boolean) => void }) {
  const [f, setF] = useState({ title: "", text: "", source_url: "", count: 5 });
  const run = useAction(
    () =>
      api.post<{ job_id: string | null; count: number }>(gpath(bid, "/content/repurpose"), {
        title: f.title,
        text: f.text,
        count: f.count,
        source_url: f.source_url || null,
      }),
    {
      invalidate: [gpath(bid, "/content")],
      success: (r) =>
        r.job_id
          ? `Splitting into ${r.count} posts. They show under Needs you in a moment.`
          : "Already split. Look under Needs you.",
      onSuccess: () => {
        setOpen(false);
        setF({ title: "", text: "", source_url: "", count: 5 });
      },
    },
  );
  const chars = f.text.trim().length;
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent
        title="Split a long piece into posts"
        description="Paste an article, transcript or newsletter. We split it into distinct posts, each in your voice, using only what the piece says. You review every one."
        wide
      >
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Title">
              {(id) => <Input id={id} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />}
            </Field>
            <Field label="Link to the original (optional)">
              {(id) => (
                <Input
                  id={id}
                  type="url"
                  placeholder="https://"
                  value={f.source_url}
                  onChange={(e) => setF({ ...f, source_url: e.target.value })}
                />
              )}
            </Field>
          </div>
          <Field label="The piece" hint={`${chars.toLocaleString()} characters · at least 400`}>
            {(id) => (
              <Textarea id={id} rows={10} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} />
            )}
          </Field>
          <div className="flex items-center justify-between gap-4">
            <label className="flex items-center gap-3 text-[14px]" htmlFor="count">
              Make
              <input
                id="count"
                type="range"
                min={2}
                max={10}
                value={f.count}
                onChange={(e) => setF({ ...f, count: Number(e.target.value) })}
                className="accent-[var(--accent)]"
              />
              <span className="w-16 tabular font-medium">{f.count} posts</span>
            </label>
            <Button variant="primary" disabled={chars < 400} loading={run.isPending} onClick={() => run.mutate()}>
              Split into posts
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

export function Content() {
  const bid = useBid();
  const search = useSearch({ strict: false }) as { view?: string; item?: string; new?: string; repurpose?: string };
  const navigate = useNavigate();
  const view = search.view ?? "calendar";
  const setSearch = (patch: Record<string, string | undefined>) =>
    navigate({ to: ".", search: { ...search, ...patch } as never, replace: true });
  const openPost = (id: string) => setSearch({ item: id });
  return (
    <div>
      <PageHeader
        title="Posts"
        subtitle="What goes out, where and when. Nothing is posted until you say yes."
        actions={
          <>
            <Button icon={<Shuffle className="size-4" />} onClick={() => setSearch({ repurpose: "1" })}>
              Split a long piece
            </Button>
            <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setSearch({ new: "1" })}>
              Write a post
            </Button>
          </>
        }
      />
      <div className="mb-5 max-w-full overflow-x-auto">
        <Segmented
          value={view}
          onChange={(v) => setSearch({ view: v })}
          options={[
            { value: "calendar", label: "Calendar" },
            { value: "needs_review", label: "Needs you" },
            { value: "published", label: "Posted" },
            { value: "all", label: "All" },
            { value: "library", label: "Files" },
          ]}
        />
      </div>
      {view === "calendar" ? (
        <PostCalendar bid={bid} onOpen={openPost} />
      ) : view === "library" ? (
        <AssetGrid bid={bid} />
      ) : (
        <PostList key={view} bid={bid} view={view} onOpen={openPost} />
      )}
      <PostSheet bid={bid} id={search.item ?? null} onClose={() => setSearch({ item: undefined })} />
      <WritePost
        bid={bid}
        open={!!search.new}
        onClose={() => setSearch({ new: undefined })}
        onMade={(id) => setSearch({ new: undefined, item: id })}
      />
      <Repurpose bid={bid} open={!!search.repurpose} setOpen={(o) => setSearch({ repurpose: o ? "1" : undefined })} />
    </div>
  );
}
