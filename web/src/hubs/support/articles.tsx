/** Help articles: what the AI may answer customers from, and the questions that still have no article. */

import { BookOpen } from "lucide-react";
import { useEffect, useState } from "react";
import { DataTable, FormSheet, LoadedList, Section, useParam } from "@/components/kit";
import { HandHere } from "@/components/review";
import { Badge, Button, EmptyState, Field, Input, PageHeader, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, sentence } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { ownRecord } from "./links";
import type { Article, Gap } from "./types";
import { Back, GapBadge, Go, Note, refresh, useGo } from "./words";

const again = (bid: string) => refresh(bid, "/ops/articles", "/success/article-gaps");

function PublishedBadge({ published }: { published: boolean }) {
  return published ? <Badge tone="good">Published</Badge> : <Badge>Draft</Badge>;
}

export function ArticlesTab({ bid }: { bid: string }) {
  const articles = useList<Article>(bpath(bid, "/ops/articles"));
  const gaps = useList<Gap>(bpath(bid, "/success/article-gaps"));
  // A check asked for among the customers may have found or closed one since this list was last read.
  // biome-ignore lint/correctness/useExhaustiveDependencies: once, when the tab opens
  useEffect(() => {
    gaps.refetch();
  }, []);
  // "?write=<words>" opens the form with a title, so a link from elsewhere can start an article.
  const [write, setWrite] = useParam("write");
  const [open, setOpen] = useState(false);
  const go = useGo();
  const start = (title?: string) => (title ? setWrite(title) : setOpen(true));
  return (
    <>
      <Section
        title="Help articles"
        subtitle="The AI answers customers only from what is published here, never from anything else."
        flush
        action={
          <Button variant="primary" onClick={() => start()}>
            Write an article
          </Button>
        }
      >
        <LoadedList list={articles}>
          {(rows) => (
            <DataTable
              label="Help articles"
              rows={rows}
              rowKey={(a) => a.id}
              onRowClick={(a) => go(ownRecord(bid, a.id))}
              hasMore={articles.hasMore}
              onMore={articles.more}
              loadingMore={articles.loadingMore}
              empty={
                <EmptyState
                  icon={<BookOpen className="size-6" />}
                  title="No help articles yet"
                  body="Write down the answers you give most often. A question that an article covers gets a drafted reply for your yes."
                  action={
                    <Button variant="primary" onClick={() => start()}>
                      Write an article
                    </Button>
                  }
                />
              }
              columns={[
                {
                  header: "Article",
                  cell: (a) => (
                    <span className="block min-w-0 max-w-2xl">
                      <span className="block font-medium">{a.title}</span>
                      <span className="block truncate text-[13px] text-muted-foreground">{a.body}</span>
                    </span>
                  ),
                },
                { header: "Status", cell: (a) => <PublishedBadge published={a.published} /> },
                {
                  header: "Last changed",
                  wide: true,
                  align: "right",
                  className: "whitespace-nowrap",
                  cell: (a) => (a.updated_at ? formatDate(a.updated_at) : "—"),
                },
              ]}
            />
          )}
        </LoadedList>
      </Section>

      <Section
        title="Questions that keep coming back"
        subtitle="Looked for every Monday: three or more solved questions on the same thing with no article behind them."
        flush
      >
        <LoadedList list={gaps} rows={2}>
          {(rows) => (
            <DataTable
              label="Questions that keep coming back"
              rows={rows}
              rowKey={(g) => g.id}
              under={(g) =>
                !g.article_id && g.status === "open" && g.decision_id ? <HandHere bid={bid} id={g.decision_id} /> : null
              }
              empty={
                <EmptyState
                  title="Nothing keeps coming back"
                  body="When the same question is answered by hand again and again, it shows up here with a button to write its article."
                />
              }
              columns={[
                {
                  header: "About",
                  cell: (g) => (
                    <span className="block">
                      <span className="block font-medium">{sentence(g.topic)}</span>
                      <span className="block text-[13px] text-muted-foreground">
                        {g.tickets === 1 ? "Asked once" : `Asked ${g.tickets} times in two months`}
                      </span>
                    </span>
                  ),
                },
                { header: "Status", cell: (g) => <GapBadge value={g.status} /> },
                {
                  header: "Next",
                  align: "right",
                  cell: (g) =>
                    g.article_id ? (
                      <Go to={ownRecord(bid, g.article_id)}>Read the article</Go>
                    ) : g.status === "open" ? (
                      <span className="inline-flex flex-wrap items-center justify-end gap-3">
                        <Button size="sm" onClick={() => start(sentence(g.topic))}>
                          Write this article
                        </Button>
                      </span>
                    ) : null,
                },
              ]}
            />
          )}
        </LoadedList>
      </Section>

      {open || write ? (
        <ArticleSheet
          bid={bid}
          title={write}
          onClose={() => {
            setOpen(false);
            if (write) setWrite(null);
          }}
        />
      ) : null}
    </>
  );
}

export function ArticleSheet({
  bid,
  article,
  title,
  words,
  onClose,
}: {
  bid: string;
  /** Changing one that exists. */
  article?: Article;
  /** A new one, started with this title. */
  title?: string;
  /** The answer it starts with. */
  words?: string;
  onClose: () => void;
}) {
  const [name, setName] = useState(article?.title ?? title ?? "");
  const [body, setBody] = useState(article?.body ?? words ?? "");
  const [published, setPublished] = useState(article?.published ?? true);
  const values = { title: name.trim(), body: body.trim(), published };
  const save = useAction(
    () =>
      article
        ? api.patch<Article>(bpath(bid, `/ops/articles/${article.id}`), values)
        : api.post<Article>(bpath(bid, "/ops/articles"), values),
    {
      invalidate: again(bid),
      success: (a) => (a.published ? "Saved and published" : "Saved as a draft"),
      onSuccess: onClose,
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title={article ? "Change this article" : "Write an article"}
      subtitle="Write it the way you would answer a customer. Short and exact is best."
      submit={article ? "Save changes" : published ? "Publish article" : "Save draft"}
      pending={save.isPending}
      disabled={!values.title || !values.body}
      onSubmit={() => save.mutate()}
    >
      <Field label="Title" hint="The question it answers, in the customer's words.">
        {(id) => <Input id={id} value={name} maxLength={200} onChange={(e) => setName(e.target.value)} required />}
      </Field>
      <Field label="The answer">
        {(id) => (
          <Textarea
            id={id}
            className="min-h-56"
            value={body}
            maxLength={50000}
            onChange={(e) => setBody(e.target.value)}
            required
          />
        )}
      </Field>
      <div className="flex items-center justify-between gap-4">
        <div>
          <p className="text-sm font-medium">Published</p>
          <p className="text-[13px] text-muted-foreground">Only published articles are used to answer customers.</p>
        </div>
        <Switch checked={published} onCheckedChange={setPublished} label="Published" />
      </div>
    </FormSheet>
  );
}

export function ArticlePage({ bid, id }: { bid: string; id: string }) {
  const articles = useList<Article>(bpath(bid, "/ops/articles"));
  return (
    <div>
      <Back bid={bid} tab="articles">
        Help articles
      </Back>
      <LoadedList list={articles}>
        {(rows) => {
          const a = rows.find((x) => x.id === id);
          return a ? (
            <ArticleView bid={bid} a={a} />
          ) : (
            <EmptyState title="This article is no longer here" body="It may have been removed." />
          );
        }}
      </LoadedList>
    </div>
  );
}

function ArticleView({ bid, a }: { bid: string; a: Article }) {
  const [editing, setEditing] = useState(false);
  const publish = useAction(
    (published: boolean) => api.patch<Article>(bpath(bid, `/ops/articles/${a.id}`), { published }),
    {
      invalidate: again(bid),
      success: (r) =>
        r.published ? "Published. It can now be used to answer customers." : "Taken down. It is a draft again.",
    },
  );
  return (
    <>
      <PageHeader
        title={a.title}
        subtitle={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <PublishedBadge published={a.published} />
            {a.updated_at ? <span>Last changed {formatDate(a.updated_at)}</span> : null}
          </span>
        }
        actions={
          <>
            <Button onClick={() => setEditing(true)}>Change</Button>
            <Button
              variant={a.published ? "secondary" : "primary"}
              loading={publish.isPending}
              onClick={() => publish.mutate(!a.published)}
            >
              {a.published ? "Take down" : "Publish"}
            </Button>
          </>
        }
      />
      {!a.published ? (
        <Note className="mb-5">This is a draft. It is not used to answer customers until you publish it.</Note>
      ) : null}
      <Section title="The answer">
        <p className="max-w-3xl whitespace-pre-wrap break-words text-sm leading-relaxed">{a.body}</p>
      </Section>
      {editing ? <ArticleSheet bid={bid} article={a} onClose={() => setEditing(false)} /> : null}
    </>
  );
}
