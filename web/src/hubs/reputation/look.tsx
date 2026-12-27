/** The brand's look for other people to follow, logos, and the pictures on posts. */
import { Download, Printer, Share2 } from "lucide-react";
import { useState } from "react";
import { Loaded, Section, useTab } from "@/components/kit";
import { Button, EmptyState, Field, Input, Segmented } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatMoney, sentence } from "@/lib/format";
import { bpath, gpath, useAction, useApi, useMe, useSees } from "@/lib/queries";
import { GuideText, plainGuide, printGuide } from "./guide";
import { brandPath, websitePath } from "./links";
import { CopyButton, Go, Note, save } from "./parts";
import { Pictures } from "./pictures";

const PARTS = ["guide", "logos", "posts"] as const;

export function LookTab({ bid }: { bid: string }) {
  const [part, setPart] = useTab(PARTS, "part");
  return (
    <>
      <Segmented
        className="mb-5"
        value={part}
        onChange={setPart}
        options={[
          { value: "guide", label: "Style guide" },
          { value: "logos", label: "Logos" },
          { value: "posts", label: "Posts" },
        ]}
      />
      {part === "guide" ? <Guide bid={bid} /> : part === "logos" ? <Logos bid={bid} /> : <Pictures bid={bid} />}
    </>
  );
}

function Guide({ bid }: { bid: string }) {
  const brand = useApi<{ current: unknown }>(gpath(bid, "/brand-book"));
  const approved = !!brand.data?.current;
  const q = useApi<{ version: number; text: string }>(approved ? gpath(bid, "/brand/style-guide?as=json") : null);
  if (!brand.data) return <Loaded query={brand}>{() => null}</Loaded>;
  if (!approved)
    return (
      <Section title="Your style guide" flush>
        <EmptyState
          title="Approve your brand first"
          body="The style guide is made from your approved brand: how you sound, your colours, and what you never write."
          action={
            <p className="text-sm">
              <Go to={brandPath(bid)}>Open your brand</Go>
            </p>
          }
        />
      </Section>
    );
  return (
    <Loaded query={q}>
      {(g) => {
        const words = plainGuide(g.text);
        const canShare = typeof navigator.share === "function";
        return (
          <Section
            title="Your style guide"
            subtitle="Give it to a designer, a writer or a printer, so everything they make looks and sounds like you."
          >
            <div className="mb-4 flex flex-wrap items-center gap-2">
              <CopyButton text={words} label="Copy it all" done="Copied" />
              <Button size="sm" icon={<Printer className="size-4" aria-hidden />} onClick={() => printGuide(g.text)}>
                Print
              </Button>
              <Button
                size="sm"
                icon={<Download className="size-4" aria-hidden />}
                onClick={() => save("style-guide.txt", words, "text/plain;charset=utf-8")}
              >
                Download
              </Button>
              {canShare ? (
                <Button
                  size="sm"
                  icon={<Share2 className="size-4" aria-hidden />}
                  onClick={() => navigator.share({ title: "Style guide", text: words }).catch(() => undefined)}
                >
                  Share
                </Button>
              ) : null}
            </div>
            <div className="rounded-xl bg-muted px-5 py-4">
              <GuideText text={g.text} />
            </div>
            <p className="mt-3 text-[13px] text-muted-foreground">
              Something not right? <Go to={brandPath(bid)}>Change your brand</Go> and the guide follows.
            </p>
          </Section>
        );
      }}
    </Loaded>
  );
}

/** A drawing shown as a picture, so nothing inside it can run. On a light card, as it will be printed. */
function Drawing({ svg, alt }: { svg: string; alt: string }) {
  return (
    <span className="flex h-32 items-center justify-center rounded-xl bg-[oklch(0.985_0_0)] p-4 ring-1 ring-border">
      <img
        src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`}
        alt={alt}
        className="max-h-full max-w-full object-contain"
      />
    </span>
  );
}

const STYLE: Record<string, string> = {
  monogram: "Your initials in a circle",
  badge: "Initials and name",
  wordmark: "Your name in letters",
  stacked: "Initials above the name",
};

interface Ways {
  items: { key: string; options: { way: string; cost_usd: [number, number] | null }[] }[];
}

function Logos({ bid }: { bid: string }) {
  const me = useMe();
  const site = websitePath(bid, "look");
  const free = useApi<{ items: { style: string; svg: string }[] }>(gpath(bid, "/logos"));
  const ways = useApi<Ways>(useSees(bid) ? bpath(bid, "/ways") : null);
  const cost = ways.data?.items.find((j) => j.key === "logo")?.options.find((o) => o.way === "advanced")?.cost_usd;
  const [brief, setBrief] = useState("");
  const [made, setMade] = useState<{ svg: string; idea: string } | null>(null);
  const draw = useAction(
    () =>
      api.post<{ svg: string; idea: string }>(gpath(bid, "/logos/advanced"), {
        brief: brief.trim(),
        confirm_cost_usd: cost?.[1],
      }),
    { success: "Your logo is drawn", onSuccess: setMade },
  );
  const usd = (n: number) => formatMoney(Math.round(n * 100), "USD");
  const range = cost ? `${usd(cost[0])} to ${usd(cost[1])}` : "";
  const start = async () => {
    if (
      await ask({
        title: "Draw a logo with AI?",
        body: `It costs about ${range}, taken from what your business may spend on AI.`,
        confirmLabel: "Draw it",
      })
    )
      draw.mutate();
  };
  const owner = !me.data || me.data.businesses?.find((b) => b.id === bid)?.role === "owner";
  return (
    <>
      <Section
        title="Logos made for you"
        subtitle="Drawn from your name and your colour. They are free and yours to use."
      >
        <Loaded query={free} rows={2}>
          {(d) => (
            <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {d.items.map((l) => (
                <li key={l.style} className="space-y-2.5">
                  <Drawing svg={l.svg} alt={STYLE[l.style] ?? sentence(l.style)} />
                  <div className="flex items-center justify-between gap-3">
                    <span className="min-w-0 text-sm">{STYLE[l.style] ?? sentence(l.style)}</span>
                    <Button size="sm" onClick={() => save(`logo-${l.style}.svg`, l.svg, "image/svg+xml")}>
                      Download
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Loaded>
        {site ? (
          <p className="mt-4 text-[13px] text-muted-foreground">
            To put one on your website, <Go to={site}>open the look of your website</Go>.
          </p>
        ) : null}
      </Section>
      <Section
        title="An original logo, drawn by AI"
        subtitle={
          range ? `Tell it what you have in mind. It costs about ${range} each time.` : "Tell it what you have in mind."
        }
      >
        {owner ? (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              start();
            }}
          >
            <Field
              label="What should it say about you?"
              hint="Such as: a calm mark with a hill and a coffee bean, no text."
            >
              {(id) => <Input id={id} maxLength={600} value={brief} onChange={(e) => setBrief(e.target.value)} />}
            </Field>
            <Button
              type="submit"
              variant="primary"
              disabled={brief.trim().length < 5 || !cost}
              loading={draw.isPending}
            >
              Draw a logo
            </Button>
          </form>
        ) : (
          <p className="text-sm text-foreground/80">
            Only an owner of the business can order this, because it costs money.
          </p>
        )}
        {made ? (
          <div className="mt-5 max-w-sm space-y-2.5">
            <Drawing svg={made.svg} alt="The logo drawn for you" />
            <p className="text-sm text-foreground/80">{made.idea}</p>
            <Note>Download it now. It is not kept here once you leave this page.</Note>
            <Button size="sm" onClick={() => save("logo.svg", made.svg, "image/svg+xml")}>
              Download
            </Button>
          </div>
        ) : null}
      </Section>
    </>
  );
}
