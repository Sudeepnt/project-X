/** Pages: every page of the website, its sections and its words. One save sends the whole draft. */
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { FormSheet } from "@/components/kit";
import { Button, Card, EmptyState, Field, Input, Sheet, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { cn } from "@/lib/cn";
import { draftPageUrl, usePublish, useSaveSite } from "./data";
import { count, Notice, Out, WaitingNote } from "./parts";
import { MAX, moved, Order, SectionCard } from "./section-editor";
import type { PageData, SectionData, Site } from "./types";
import { SECTION_TYPES, SLUG_OK, sectionHint, sectionName, toSlug } from "./words";

/** Edits not yet saved, kept while the person looks at another tab. */
const UNSAVED = new Map<string, PageData[]>();
const copy = (pages: PageData[]): PageData[] => JSON.parse(JSON.stringify(pages)) as PageData[];

/** What stops a save, in plain sentences. The server checks the same things, less kindly. */
function problems(pages: PageData[]): string[] {
  const out: string[] = [];
  const slugs = pages.map((p) => p.slug);
  for (const p of pages) {
    const name = p.title.trim() || "A page";
    if (!p.title.trim()) out.push("Every page needs a name for the menu.");
    if (!SLUG_OK.test(p.slug)) out.push(`“${name}” needs an address ending of small letters, digits and hyphens.`);
    if (slugs.filter((s) => s === p.slug).length > 1) out.push(`Two pages share the address ending “${p.slug}”.`);
    if (p.sections.some((s) => (s.items ?? []).some((i) => !i.title.trim())))
      out.push(`“${name}” has a card without its first box filled in.`);
  }
  if (pages[0]?.slug !== "home") out.push("The first page must be the home page.");
  return [...new Set(out)];
}

export function PagesTab({ bid, site }: { bid: string; site: Site }) {
  const [pages, setPages] = useState<PageData[]>(() => UNSAVED.get(site.id) ?? copy(site.pages));
  const [dirty, setDirty] = useState(UNSAVED.has(site.id));
  const [open, setOpen] = useState(0);
  const [adding, setAdding] = useState(false);
  const [picking, setPicking] = useState(false);
  const save = useSaveSite(bid, site.id);
  const publish = usePublish(bid, site.id);

  // Follow the server while nothing is being edited (an AI rewrite, another person's save).
  const fromServer = JSON.stringify(site.pages);
  // biome-ignore lint/correctness/useExhaustiveDependencies: only when the saved pages change
  useEffect(() => {
    if (!dirty) setPages(copy(site.pages));
  }, [fromServer]);

  const change = (next: PageData[]) => {
    setPages(next);
    setDirty(true);
    UNSAVED.set(site.id, next);
  };
  const discard = () => {
    UNSAVED.delete(site.id);
    setPages(copy(site.pages));
    setDirty(false);
  };
  const at = Math.min(open, Math.max(0, pages.length - 1));
  const page = pages[at];
  const setPage = (patch: Partial<PageData>) => change(pages.map((p, i) => (i === at ? { ...p, ...patch } : p)));
  const setSections = (sections: SectionData[]) => setPage({ sections });
  const stops = problems(pages);
  const live = site.status === "published";
  const waiting = site.pending_decision_id;

  const movePage = (i: number, by: number) => {
    change(moved(pages, i, by));
    if (i === at) setOpen(i + by);
    else if (i + by === at) setOpen(i);
  };
  const removePage = async (i: number) => {
    const p = pages[i];
    if (!p) return;
    const yes = await ask({
      title: `Remove the page “${p.title || p.slug}”?`,
      body:
        p.slug === "contact"
          ? "The main button and the contact form lead to this page. Without it, visitors who press them get an error. Remove it only if you add another page with the address ending “contact”."
          : "Its sections and words go with it once you save.",
      confirmLabel: "Remove page",
      destructive: true,
    });
    if (!yes) return;
    change(pages.filter((_, j) => j !== i));
    setOpen(0);
  };

  if (!page) {
    return (
      <EmptyState
        title="This website has no pages"
        body="Add a first page. It becomes the home page."
        action={
          <Button
            variant="primary"
            onClick={() => change([{ slug: "home", title: "Home", sections: [{ type: "hero", title: site.name }] }])}
          >
            Add the home page
          </Button>
        }
      />
    );
  }
  const draftUrl = draftPageUrl(site, page.slug);
  return (
    <>
      {waiting ? (
        <WaitingNote bid={bid} id={waiting}>
          A request to go live is waiting. It holds the pages as they were when it was sent: what you change now needs a
          new request.
        </WaitingNote>
      ) : null}

      <Card className="sticky top-16 z-10 mb-5 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3">
        <p className="min-w-0 flex-1 basis-60 text-[13px] text-foreground/80" aria-live="polite">
          {dirty
            ? "You have changes that are not saved."
            : live
              ? "Saved to your draft. Visitors see the last version you put live."
              : "Saved to your draft. Nobody sees it until you put it live."}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          {dirty ? (
            <Button variant="ghost" onClick={discard} disabled={save.isPending}>
              Undo my changes
            </Button>
          ) : null}
          <Button
            variant={dirty ? "primary" : "secondary"}
            loading={save.isPending}
            disabled={!dirty || stops.length > 0}
            onClick={() =>
              save.mutate(
                { pages },
                {
                  onSuccess: () => {
                    UNSAVED.delete(site.id);
                    setDirty(false);
                  },
                },
              )
            }
          >
            Save changes
          </Button>
          <Button
            variant={dirty ? "secondary" : "primary"}
            loading={publish.isPending}
            disabled={dirty || !!waiting}
            onClick={() => publish.mutate()}
          >
            {live ? "Put changes live" : "Put it live"}
          </Button>
        </div>
      </Card>
      {dirty && stops.length ? (
        <Notice tone="warning">
          <p className="font-medium">Before you can save</p>
          <ul className="mt-1 list-disc space-y-0.5 ps-5">
            {stops.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </Notice>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[17rem_minmax(0,1fr)]">
        <div>
          <Card className="overflow-hidden">
            <div className="flex items-center justify-between px-4 pt-4 pb-2">
              <h2 className="text-sm font-semibold">Pages in your menu</h2>
              <span className="text-xs text-muted-foreground">{count(pages.length, MAX.pages)}</span>
            </div>
            <ul className="divide-y divide-border border-t border-border">
              {pages.map((p, i) => (
                <li
                  // biome-ignore lint/suspicious/noArrayIndexKey: a page being renamed has no steady name yet
                  key={`${i}-${p.slug}`}
                  className={cn("flex items-center gap-1 ps-1 pe-2", i === at && "bg-accent")}
                >
                  <button
                    type="button"
                    aria-current={i === at ? "page" : undefined}
                    onClick={() => setOpen(i)}
                    className="min-w-0 flex-1 rounded-md px-3 py-2.5 text-start"
                  >
                    <span className={cn("block truncate text-sm font-medium", i === at && "text-link")}>
                      {p.title || "No name yet"}
                    </span>
                    <span className="block text-xs text-muted-foreground">
                      {p.slug === "home" ? "Your front page" : `/${p.slug}`} ·{" "}
                      {p.sections.length === 1 ? "1 section" : `${p.sections.length} sections`}
                    </span>
                  </button>
                  <Order
                    what={`the page ${p.title}`}
                    onUp={i > 1 ? () => movePage(i, -1) : undefined}
                    onDown={i > 0 && i < pages.length - 1 ? () => movePage(i, 1) : undefined}
                    onRemove={i > 0 ? () => removePage(i) : undefined}
                  />
                </li>
              ))}
            </ul>
            <div className="border-t border-border p-3">
              <Button
                size="sm"
                icon={<Plus className="size-3.5" aria-hidden />}
                disabled={pages.length >= MAX.pages}
                onClick={() => setAdding(true)}
              >
                Add a page
              </Button>
            </div>
          </Card>
        </div>

        <div className="min-w-0 space-y-4">
          <Card className="p-4 sm:p-5">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Name in the menu">
                {(id) => (
                  <Input
                    id={id}
                    maxLength={80}
                    value={page.title}
                    onChange={(e) => setPage({ title: e.target.value })}
                  />
                )}
              </Field>
              {page.slug === "home" && at === 0 ? (
                <Field label="Address ending" hint="The home page is the front of your website.">
                  {(id) => <Input id={id} value="Front page" disabled readOnly />}
                </Field>
              ) : (
                <Field
                  label="Address ending"
                  hint="Small letters, digits and hyphens. It comes after your website's address."
                  error={SLUG_OK.test(page.slug) ? null : "Small letters, digits and hyphens only."}
                >
                  {(id) => (
                    <Input
                      id={id}
                      maxLength={41}
                      value={page.slug}
                      onChange={(e) => {
                        const slug = e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-");
                        setPage({ slug });
                      }}
                    />
                  )}
                </Field>
              )}
            </div>
            <Field
              label="Shown under this page on a search"
              hint={`One or two sentences, 50 to 160 letters (now ${(page.description ?? "").length}). Leave it empty and the page's first words are used.`}
              className="mt-3"
            >
              {(id) => (
                <Textarea
                  id={id}
                  maxLength={160}
                  className="min-h-16"
                  value={page.description ?? ""}
                  onChange={(e) => setPage({ description: e.target.value.replace(/\n/g, " ") })}
                />
              )}
            </Field>
            {draftUrl ? (
              <p className="mt-3 text-[13px] text-muted-foreground">
                <Out href={draftUrl} className="text-[13px]">
                  See this page's draft
                </Out>{" "}
                {dirty ? "(it shows what you last saved)" : null}
              </p>
            ) : null}
          </Card>

          {page.sections.map((s, i) => (
            <SectionCard
              // biome-ignore lint/suspicious/noArrayIndexKey: sections have no id; the boxes are controlled
              key={`${page.slug}-${i}`}
              section={s}
              index={i}
              total={page.sections.length}
              onChange={(next) => setSections(page.sections.map((x, j) => (j === i ? next : x)))}
              onMove={(by) => setSections(moved(page.sections, i, by))}
              onRemove={() => setSections(page.sections.filter((_, j) => j !== i))}
            />
          ))}
          {!page.sections.length ? (
            <Card>
              <EmptyState title="This page is empty" body="Add a first section." />
            </Card>
          ) : null}
          <div className="flex flex-wrap items-center gap-3">
            <Button
              icon={<Plus className="size-4" aria-hidden />}
              disabled={page.sections.length >= MAX.sections}
              onClick={() => setPicking(true)}
            >
              Add a section
            </Button>
            <span className="text-xs text-muted-foreground">{count(page.sections.length, MAX.sections)} sections</span>
          </div>
        </div>
      </div>

      <AddPage
        open={adding}
        taken={pages.map((p) => p.slug)}
        onClose={() => setAdding(false)}
        onAdd={(p) => {
          change([...pages, p]);
          setOpen(pages.length);
          setAdding(false);
        }}
      />
      <Sheet
        open={picking}
        onOpenChange={setPicking}
        title="Add a section"
        subtitle="It is added at the end of the page. Move it up with the arrows."
      >
        <ul className="space-y-2">
          {SECTION_TYPES.map((t) => (
            <li key={t}>
              <button
                type="button"
                onClick={() => {
                  setSections([...page.sections, { type: t, title: "", text: "", button: "", items: [] }]);
                  setPicking(false);
                }}
                className="block w-full rounded-xl px-4 py-3 text-start ring-1 ring-border hover:bg-muted"
              >
                <span className="block text-sm font-medium">{sectionName(t)}</span>
                <span className="block text-[13px] text-muted-foreground">{sectionHint(t)}</span>
              </button>
            </li>
          ))}
        </ul>
      </Sheet>
    </>
  );
}

function AddPage({
  open,
  taken,
  onClose,
  onAdd,
}: {
  open: boolean;
  taken: string[];
  onClose: () => void;
  onAdd: (p: PageData) => void;
}) {
  const [title, setTitle] = useState("");
  const [slug, setSlug] = useState<string | null>(null);
  const ending = slug ?? toSlug(title);
  const clash = taken.includes(ending);
  const bad = !!ending && !SLUG_OK.test(ending);
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add a page"
      subtitle="It appears at the end of your website's menu. It is saved with the rest when you press Save changes."
      submit="Add page"
      disabled={!title.trim() || !ending || clash || bad}
      onSubmit={() => {
        onAdd({ slug: ending, title: title.trim(), sections: [{ type: "text", title: title.trim(), text: "" }] });
        setTitle("");
        setSlug(null);
      }}
    >
      <Field label="Name in the menu" hint="For example: Prices, Our team, Where we deliver.">
        {(id) => <Input id={id} autoFocus maxLength={80} value={title} onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <Field
        label="Address ending"
        hint="Made from the name. It comes after your website's address."
        error={clash ? "Another page already ends this way." : bad ? "Small letters, digits and hyphens only." : null}
      >
        {(id) => (
          <Input
            id={id}
            maxLength={41}
            value={ending}
            onChange={(e) => setSlug(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-"))}
          />
        )}
      </Field>
    </FormSheet>
  );
}
