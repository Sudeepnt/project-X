/** What a visitor sees: pick a kind of visitor, and the page is sketched the way the site would change it. */
import { ArrowUp, Sparkles } from "lucide-react";
import { type ReactNode, useRef, useState } from "react";
import { Section } from "@/components/kit";
import { Field, Segmented, Select, Skeleton } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { bpath, useApi } from "@/lib/queries";
import { publicAddress, sitePath } from "./data";
import { Notice, Out } from "./parts";
import type { LiveState, OffersAnswer, PageData, Preview, PreviewChange, Site } from "./types";
import { whereWord } from "./words";

export function PreviewSection({ bid, site, state }: { bid: string; site: Site; state: LiveState }) {
  const [as, setAs] = useState<string | null>(null);
  const [page, setPage] = useState("home");
  const [offer, setOffer] = useState("");
  const [words, setWords] = useState<"draft" | "approved">("draft");
  const offers = useApi<OffersAnswer>(bpath(bid, "/product/offers"));
  const query = new URLSearchParams({ page, words });
  if (as) query.set("as", as);
  if (offer) query.set("offer", offer);
  const q = useApi<Preview>(
    state.state === "not_published" ? null : sitePath(bid, site.id, `/live/preview?${query.toString()}`),
  );
  // Keep the last answer on screen while the next one loads, so the sketch does not jump.
  const last = useRef<Preview | undefined>(undefined);
  if (q.data) last.current = q.data;
  const data = q.data ?? last.current;
  const address = publicAddress(site);

  if (state.state === "not_published") {
    return (
      <Section title="What a visitor sees">
        <p className="text-[14px] text-muted">
          Once your website is live, you can see here what a first-time visitor and a returning visitor will see.
        </p>
      </Section>
    );
  }
  const selling = (offers.data?.items ?? []).filter((o) => o.active);
  const current = as ?? data?.as ?? "";
  const sketchPage = site.pages.find((p) => p.slug === page) ?? site.pages[0];
  return (
    <Section
      title="What a visitor sees"
      subtitle="Pick a visitor. The sketch shows what the website changes for them, with the exact words."
    >
      <div className="grid gap-5 lg:grid-cols-[minmax(0,19rem)_minmax(0,1fr)]">
        <div className="space-y-4">
          <fieldset>
            <legend className="mb-2 text-[13px] font-medium text-text-2">See it as</legend>
            {data ? (
              <div className="space-y-1.5">
                {data.choices.map((c) => (
                  <label
                    key={c.as}
                    className={cn(
                      "flex cursor-pointer items-start gap-2.5 rounded-[12px] px-3 py-2 text-[14px] ring-1",
                      current === c.as ? "bg-accent-soft ring-accent" : "ring-hairline hover:bg-fill-2",
                    )}
                  >
                    <input
                      type="radio"
                      name="see-as"
                      value={c.as}
                      checked={current === c.as}
                      onChange={() => setAs(c.as)}
                      className="mt-1 accent-[var(--accent)]"
                    />
                    <span>{c.who}</span>
                  </label>
                ))}
              </div>
            ) : (
              <Skeleton className="h-40" />
            )}
          </fieldset>
          {selling.length > 1 && data?.offer ? (
            <Field label="The service they read about">
              {(id) => (
                <Select
                  id={id}
                  value={offer || (selling.find((o) => o.name === data.offer)?.key ?? "")}
                  onChange={(e) => setOffer(e.target.value)}
                >
                  {selling.map((o) => (
                    <option key={o.key} value={o.key}>
                      {o.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ) : null}
          {site.pages.length > 1 ? (
            <Field label="On the page">
              {(id) => (
                <Select id={id} value={page} onChange={(e) => setPage(e.target.value)}>
                  {site.pages.map((p) => (
                    <option key={p.slug} value={p.slug}>
                      {p.title}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ) : null}
          {state.words_changed ? (
            <div>
              <p className="mb-1.5 text-[13px] font-medium text-text-2">With which words</p>
              <Segmented
                size="sm"
                value={words}
                onChange={setWords}
                options={[
                  { value: "draft", label: "Your new words" },
                  { value: "approved", label: "What is live now" },
                ]}
              />
            </div>
          ) : null}
        </div>

        <div className="min-w-0">
          {q.error ? (
            <Notice tone="warning">{errorMessage(q.error)} Pick another page: this one may not be live yet.</Notice>
          ) : data ? (
            <>
              <Sketch site={site} page={sketchPage} preview={data} />
              <ChangeList preview={data} />
              <p className="mt-3 text-[12.5px] text-muted">
                A sketch, not your real design. {state.on ? "" : "The living site is off, so nobody sees this yet. "}
                {address ? (
                  <Out href={address} className="text-[12.5px]">
                    Open the real website
                  </Out>
                ) : null}
              </p>
            </>
          ) : (
            <Skeleton className="h-72" />
          )}
        </div>
      </div>
    </Section>
  );
}

/* ------------------------------------------------------------------ the sketch */

/** A changed part, ringed and named, so it stands out without relying on colour alone. */
function Changed({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <div className={cn("relative rounded-[10px] ring-2 ring-accent", className)}>
      <span className="absolute -top-2.5 start-3 inline-flex items-center gap-1 rounded-full bg-accent-fill px-2 py-0.5 text-[12px] font-medium text-on-accent">
        <Sparkles className="size-3" aria-hidden />
        {label}
      </span>
      {children}
    </div>
  );
}

function FakeButton({ children, strong }: { children: ReactNode; strong?: boolean }) {
  return (
    <span
      className={cn(
        "inline-block max-w-full truncate rounded-[9px] px-3 py-1.5 text-[13px] font-medium",
        strong ? "bg-accent-fill text-on-accent" : "bg-fill text-text",
      )}
    >
      {children}
    </span>
  );
}

function Sketch({ site, page, preview }: { site: Site; page?: PageData; preview: Preview }) {
  const by = (slot: string): PreviewChange | undefined => preview.changes.find((c) => c.slot === slot);
  const strip = by("strip");
  const bar = by("bar");
  const mainButton = by("hero_button");
  const contact = by("contact");
  const moved = preview.changes.some((c) => c.slot === "order");
  const hero = page?.sections.find((s) => s.type === "hero");
  const services = page?.sections.find((s) => s.type === "services");
  const hasForm = page?.sections.some((s) => s.type === "contact");
  // The visitor's service goes first when the site moves it; the rest keep their order.
  const cards = [...(services?.items ?? [])];
  const mine = moved && preview.offer ? cards.findIndex((i) => i.title === preview.offer) : -1;
  if (mine > 0) cards.unshift(...cards.splice(mine, 1));
  return (
    <figure
      className="overflow-hidden rounded-[14px] bg-surface-2 ring-1 ring-hairline"
      aria-label={`Sketch of the page for: ${preview.who}`}
    >
      <div className="flex items-center gap-1.5 border-b border-hairline bg-fill-2 px-3 py-2">
        <span className="size-2 rounded-full bg-fill" />
        <span className="size-2 rounded-full bg-fill" />
        <span className="size-2 rounded-full bg-fill" />
        <span className="ms-2 truncate text-[12px] text-muted">{preview.who}</span>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-hairline px-4 py-2.5">
        <span className="truncate text-[13.5px] font-semibold">{site.name}</span>
        <span className="flex flex-wrap gap-x-3 text-[12.5px] text-muted">
          {site.pages.slice(0, 5).map((p) => (
            <span key={p.slug} className={cn(p.slug === page?.slug && "font-medium text-text")}>
              {p.title}
            </span>
          ))}
        </span>
      </div>

      <div className="space-y-4 px-4 py-4">
        {strip ? (
          <Changed label={whereWord(strip.where)}>
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 px-3 pt-4 pb-3">
              <span className="text-[14px]">{strip.text}</span>
              <span className="flex items-center gap-2">
                {strip.button ? <FakeButton strong>{strip.button}</FakeButton> : null}
                <span className="text-[12.5px] text-muted underline">Hide</span>
              </span>
            </div>
          </Changed>
        ) : null}

        <div>
          <p className="text-[19px] font-semibold tracking-[-0.02em]">{hero?.title || page?.title || site.name}</p>
          {hero?.text ? <p className="mt-1 text-[13.5px] text-text-2">{hero.text}</p> : null}
          {mainButton ? (
            <Changed label={whereWord(mainButton.where)} className="mt-4 inline-block max-w-full">
              <div className="px-3 pt-4 pb-3">
                <FakeButton strong>{mainButton.button}</FakeButton>
              </div>
            </Changed>
          ) : hero?.button ? (
            <div className="mt-3">
              <FakeButton strong>{hero.button}</FakeButton>
            </div>
          ) : null}
        </div>

        {cards.length ? (
          <div>
            <p className="mb-2 text-[13px] font-medium text-text-2">{services?.title || "What you offer"}</p>
            <div className="grid gap-2 sm:grid-cols-3">
              {cards.slice(0, 3).map((item, i) => {
                const first = moved && i === 0 && item.title === preview.offer;
                const card = (
                  <div
                    key={item.title}
                    className={cn("h-full rounded-[10px] px-3 py-2.5", first ? "pt-4" : "ring-1 ring-hairline")}
                  >
                    <p className="text-[13.5px] font-medium">{item.title}</p>
                    {item.price ? <p className="mt-0.5 text-[12.5px] text-muted">{item.price}</p> : null}
                  </div>
                );
                return first ? (
                  <Changed key={item.title} label="Moved first">
                    {card}
                  </Changed>
                ) : (
                  card
                );
              })}
            </div>
          </div>
        ) : null}

        {contact || hasForm ? (
          <div className="rounded-[10px] px-3 py-3 ring-1 ring-hairline">
            <p className="text-[13px] font-medium text-text-2">Contact form</p>
            {contact ? (
              <Changed label={whereWord(contact.where)} className="mt-3">
                <p className="px-3 pt-4 pb-2.5 text-[13.5px]">{contact.text}</p>
              </Changed>
            ) : null}
            <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
              <span className="h-7 rounded-[8px] bg-fill-2" />
              <span className="h-7 rounded-[8px] bg-fill-2" />
            </div>
          </div>
        ) : null}

        {!preview.changes.length ? (
          <p className="rounded-[10px] bg-fill-2 px-3 py-2.5 text-[13.5px] text-text-2">
            {preview.say ?? "Nothing changes for this visitor."}
          </p>
        ) : null}
      </div>

      {bar ? (
        <div className="border-t border-hairline bg-surface px-4 pt-5 pb-3">
          <Changed label={whereWord(bar.where)}>
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 px-3 pt-4 pb-3">
              <span className="text-[14px]">{bar.text}</span>
              <span className="flex items-center gap-2">
                {bar.button ? <FakeButton strong>{bar.button}</FakeButton> : null}
                <span className="text-[12.5px] text-muted underline">Hide</span>
              </span>
            </div>
          </Changed>
        </div>
      ) : null}
    </figure>
  );
}

/** Every change in words, so nothing depends on reading the sketch. */
function ChangeList({ preview }: { preview: Preview }) {
  if (!preview.changes.length) return null;
  return (
    <ul className="mt-4 space-y-2.5" aria-label="What changes for this visitor">
      {preview.changes.map((c) => (
        <li key={`${c.nudge}-${c.slot}`} className="flex items-start gap-2.5 text-[14px]">
          <ArrowUp className="mt-0.5 size-4 shrink-0 rotate-45 text-accent" aria-hidden />
          <span className="min-w-0">
            <span className="font-medium">{c.title}. </span>
            <span className="text-text-2">{c.what}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}
