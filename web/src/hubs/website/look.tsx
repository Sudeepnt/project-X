/** Look: the theme, the name on the site and the logo. */
import { useEffect, useState } from "react";
import { Facts, FormSheet, Section } from "@/components/kit";
import { Button, Field, Input, Textarea } from "@/components/ui";
import { cn } from "@/lib/cn";
import { gpath, useApi } from "@/lib/queries";
import { useSaveSite } from "./data";
import { brandPath } from "./links";
import { Go, LogoImage } from "./parts";
import type { Site } from "./types";

/**
 * A small sample of each look. These are pictures of the public website, which looks the same whether the
 * cockpit is light or dark, so their colours are fixed on purpose. A look the server adds later still shows,
 * as a plain card.
 */
const SWATCH: Record<string, string> = {
  clean: "bg-white text-neutral-900 font-sans",
  studio: "bg-neutral-900 text-white font-sans font-bold",
  warm: "bg-amber-50 text-amber-950 font-sans rounded-[14px]",
  editorial: "bg-stone-100 text-stone-900 font-serif",
};

export function LookTab({ bid, site }: { bid: string; site: Site }) {
  const save = useSaveSite(bid, site.id, "Look saved to your draft");
  const rename = useSaveSite(bid, site.id, "Name saved to your draft");
  const [name, setName] = useState(site.name);
  const [pick, setPick] = useState(false);
  const [paste, setPaste] = useState(false);
  useEffect(() => setName(site.name), [site.name]);
  const looks = Object.entries(site.themes ?? {});
  const live = site.status === "published";
  return (
    <>
      <Section
        title="The look"
        subtitle={
          live
            ? "Saved to your draft at once. Visitors see it after you put changes live."
            : "Saved to your draft at once."
        }
      >
        <div role="radiogroup" aria-label="The look" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {looks.map(([key, label]) => {
            const on = site.theme === key;
            return (
              // biome-ignore lint/a11y/useSemanticElements: a card that is picked, drawn as a button
              <button
                key={key}
                type="button"
                role="radio"
                aria-checked={on}
                disabled={save.isPending}
                onClick={() => !on && save.mutate({ theme: key })}
                className={cn(
                  "rounded-[14px] p-2 text-start ring-1 transition-shadow",
                  on ? "ring-2 ring-accent" : "ring-hairline hover:bg-fill-2",
                )}
              >
                <span
                  className={cn(
                    "flex h-20 items-center justify-center rounded-[10px] px-2 text-center text-[15px] ring-1 ring-hairline",
                    SWATCH[key] ?? "bg-fill-2 text-text",
                  )}
                  aria-hidden
                >
                  {site.name}
                </span>
                <span className="mt-2 flex items-center justify-between gap-2 px-1 text-[13.5px] font-medium">
                  {label}
                  {on ? <span className="text-[12.5px] text-accent">Chosen</span> : null}
                </span>
              </button>
            );
          })}
        </div>
      </Section>

      <Section title="Name and logo">
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim() && name.trim() !== site.name) rename.mutate({ name: name.trim() });
          }}
        >
          <Field
            label="Name on the site"
            hint="Shown at the top of every page and in the browser tab."
            className="min-w-0 flex-1 basis-64"
          >
            {(id) => <Input id={id} maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <Button
            type="submit"
            loading={rename.isPending}
            disabled={!name.trim() || name.trim() === site.name}
            className="mb-[26px]"
          >
            Save name
          </Button>
        </form>
        <div className="mt-5 flex flex-wrap items-center gap-4 border-t border-hairline pt-5">
          <LogoImage svg={site.settings?.logo ?? ""} size={64} alt="Your logo" />
          <div className="min-w-0 flex-1 basis-52">
            <p className="text-[14px] font-medium">Logo</p>
            <p className="text-[13px] text-muted">
              {site.settings?.logo?.includes("<svg") && site.settings.logo.length > 60
                ? "Shown next to your name at the top of every page."
                : "No logo yet. Pick one of ours or paste your own."}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setPick(true)}>Pick another</Button>
            <Button variant="ghost" onClick={() => setPaste(true)}>
              Paste your own
            </Button>
          </div>
        </div>
      </Section>

      <Section title="From your brand" subtitle="These come from your brand and cannot be changed here yet.">
        <Facts
          rows={[
            [
              "Main colour",
              site.settings?.primary ? (
                <span key="colour" className="inline-flex items-center gap-2">
                  <span
                    className="inline-block size-4 rounded-full ring-1 ring-hairline"
                    style={{ background: site.settings.primary }}
                    aria-hidden
                  />
                  {site.settings.primary}
                </span>
              ) : null,
            ],
            ["Address at the foot of each page", site.settings?.address || "None"],
            ["Extra styling", site.custom_css ? "Written by AI for this website" : null],
          ]}
        />
        <p className="mt-3 text-[13px] text-muted">
          <Go to={brandPath(bid)}>Open your brand</Go>
        </p>
      </Section>

      <PickLogo bid={bid} site={site} open={pick} onClose={() => setPick(false)} />
      <PasteLogo bid={bid} site={site} open={paste} onClose={() => setPaste(false)} />
    </>
  );
}

function PickLogo({ bid, site, open, onClose }: { bid: string; site: Site; open: boolean; onClose: () => void }) {
  const { data } = useApi<{ items: { style: string; svg: string }[] }>(open ? gpath(bid, "/logos") : null);
  const [chosen, setChosen] = useState<number | null>(null);
  const save = useSaveSite(bid, site.id, "Logo saved to your draft");
  const items = data?.items ?? [];
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Pick a logo"
      subtitle="Four simple logos made from your name and colour. Free."
      submit="Use this logo"
      pending={save.isPending}
      disabled={chosen === null}
      onSubmit={() => {
        const svg = chosen === null ? null : items[chosen]?.svg;
        if (svg) save.mutate({ logo_svg: svg }, { onSuccess: onClose });
      }}
    >
      <div role="radiogroup" aria-label="Logos" className="grid grid-cols-2 gap-3">
        {items.map((l, i) => (
          // biome-ignore lint/a11y/useSemanticElements: a picture that is picked, drawn as a button
          <button
            key={l.style}
            type="button"
            role="radio"
            aria-checked={chosen === i}
            aria-label={`Logo ${i + 1}`}
            onClick={() => setChosen(i)}
            className={cn(
              "flex items-center justify-center rounded-[14px] p-4 ring-1",
              chosen === i ? "ring-2 ring-accent" : "ring-hairline hover:bg-fill-2",
            )}
          >
            <LogoImage svg={l.svg} size={96} alt="" />
          </button>
        ))}
      </div>
      {data && !items.length ? <p className="text-[14px] text-muted">No logos to offer right now.</p> : null}
    </FormSheet>
  );
}

function PasteLogo({ bid, site, open, onClose }: { bid: string; site: Site; open: boolean; onClose: () => void }) {
  const [svg, setSvg] = useState("");
  const save = useSaveSite(bid, site.id, "Logo saved to your draft");
  const looksRight = /<svg[\s>]/i.test(svg);
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Paste your own logo"
      subtitle="A logo saved as SVG, the format designers hand over. Anything in it that is not a drawing is removed."
      submit="Save logo"
      pending={save.isPending}
      disabled={!looksRight}
      onSubmit={() =>
        save.mutate(
          { logo_svg: svg.trim() },
          {
            onSuccess: () => {
              setSvg("");
              onClose();
            },
          },
        )
      }
    >
      <Field
        label="The text of your .svg file"
        hint="Ask your designer for the .svg file, open it in a text editor and paste everything here."
        error={svg.trim() && !looksRight ? "This does not look like an SVG drawing. It should start with <svg." : null}
      >
        {(id) => (
          <Textarea
            id={id}
            rows={8}
            maxLength={60000}
            className="font-mono text-[12.5px]"
            value={svg}
            onChange={(e) => setSvg(e.target.value)}
          />
        )}
      </Field>
      {looksRight ? (
        <div className="flex items-center gap-3">
          <LogoImage svg={svg} size={72} alt="How your logo looks" />
          <span className="text-[13px] text-muted">How it looks.</span>
        </div>
      ) : null}
    </FormSheet>
  );
}
