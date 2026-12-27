/** No website yet: the three ways to get one, and the one button that makes the free one. */
import { Globe, X } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Section } from "@/components/kit";
import { Badge, Button, Card, Field, Input, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useAction } from "@/lib/queries";
import { sitesPath } from "./data";
import type { Site, WayOption, Ways } from "./types";

interface Sold {
  name: string;
  description: string;
  price: string;
}
const NOTHING_YET: Sold = { name: "", description: "", price: "" };

export function FirstSite({ bid, ways, themes }: { bid: string; ways?: Ways; themes?: Record<string, string> }) {
  const looks = Object.entries(themes ?? {});
  const [theme, setTheme] = useState(looks[0]?.[0] ?? "");
  const [about, setAbout] = useState("");
  const [sells, setSells] = useState<Sold[]>([{ ...NOTHING_YET }]);
  const change = (i: number, patch: Partial<Sold>) => setSells(sells.map((s, n) => (n === i ? { ...s, ...patch } : s)));
  const create = useAction(
    () =>
      api.post<Site>(sitesPath(bid), {
        ...(theme ? { theme } : {}),
        about: about.trim(),
        sells: sells
          .filter((s) => s.name.trim())
          .map((s) => ({ title: s.name.trim(), text: s.description.trim(), price: s.price.trim() })),
      }),
    { invalidate: [sitesPath(bid)], success: "Your website is ready as a draft" },
  );
  const options = ways?.options ?? [];
  const free = options.find((o) => o.free);
  return (
    <>
      <Card className="mb-5 p-6">
        <div className="flex items-start gap-4">
          <span className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-accent text-link">
            <Globe className="size-6" aria-hidden />
          </span>
          <div className="min-w-0">
            <h2 className="text-[19px] font-semibold tracking-[-0.02em]">You don't have a website yet</h2>
            <p className="mt-1 max-w-2xl text-sm text-foreground/80">
              Answer two questions and we make a first version: a home page, what you offer, about you and a contact
              form. It starts as a draft only you can see, and you can change every word before it goes live.
            </p>
          </div>
        </div>
        <div className="mt-6">
          <Field label="What do you do, and for whom?" hint="One or two sentences, as you would say it to a customer.">
            {(id) => (
              <Textarea
                id={id}
                rows={2}
                maxLength={1500}
                placeholder="We help runners in Leeds get back on their feet after an injury."
                value={about}
                onChange={(e) => setAbout(e.target.value)}
              />
            )}
          </Field>
        </div>
        <fieldset className="mt-5">
          <legend className="text-[13px] font-medium text-foreground/80">What do you sell?</legend>
          <p className="mb-2 text-[13px] text-muted-foreground">
            Your website remembers which of these a visitor read about, and brings them back to it.
          </p>
          <ul className="space-y-2">
            {sells.map((s, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: rows are only added at the end and removed by place
              <li key={i} className="grid gap-2 sm:grid-cols-[1fr_1.4fr_120px_36px]">
                <Input
                  aria-label={`Name of number ${i + 1}`}
                  placeholder="Sports massage"
                  maxLength={200}
                  value={s.name}
                  onChange={(e) => change(i, { name: e.target.value })}
                />
                <Input
                  aria-label={`About number ${i + 1}`}
                  placeholder="45 minutes, in the clinic or at home"
                  maxLength={1500}
                  value={s.description}
                  onChange={(e) => change(i, { description: e.target.value })}
                />
                <Input
                  aria-label={`Price of number ${i + 1}, as customers read it`}
                  placeholder="Price"
                  maxLength={60}
                  value={s.price}
                  onChange={(e) => change(i, { price: e.target.value })}
                />
                {sells.length > 1 ? (
                  <Button
                    variant="ghost"
                    aria-label={`Remove number ${i + 1}`}
                    className="justify-self-start px-2"
                    onClick={() => setSells(sells.filter((_, n) => n !== i))}
                    icon={<X className="size-4" aria-hidden />}
                  />
                ) : null}
              </li>
            ))}
          </ul>
          {sells.length < 12 ? (
            <Button size="sm" className="mt-2" onClick={() => setSells([...sells, { ...NOTHING_YET }])}>
              Add another
            </Button>
          ) : null}
        </fieldset>
        {looks.length ? (
          <fieldset className="mt-5">
            <legend className="mb-2 text-[13px] font-medium text-foreground/80">
              Pick a look (you can change it later)
            </legend>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {looks.map(([key, label]) => (
                <label
                  key={key}
                  className={cn(
                    "flex cursor-pointer items-center gap-2 rounded-xl px-3 py-2.5 text-sm ring-1",
                    theme === key ? "bg-accent text-link ring-ring" : "ring-border hover:bg-muted",
                  )}
                >
                  <input
                    type="radio"
                    name="look"
                    value={key}
                    checked={theme === key}
                    onChange={() => setTheme(key)}
                    className="accent-primary"
                  />
                  <span className="font-medium">{label}</span>
                </label>
              ))}
            </div>
          </fieldset>
        ) : null}
        <div className="mt-5 flex flex-wrap items-center gap-3">
          <Button variant="primary" size="lg" loading={create.isPending} onClick={() => create.mutate()}>
            Make my website
          </Button>
          {free ? <span className="text-[13px] text-muted-foreground">{free.cost}</span> : null}
        </div>
      </Card>
      {options.length ? (
        <Section title="Three ways to get it made" subtitle={ways?.notes}>
          <div className="grid gap-3 md:grid-cols-3">
            {options.map((o) => (
              <WayCard key={o.way} option={o}>
                {o.free ? null : (
                  <p className="mt-3 text-[13px] text-muted-foreground">
                    Make the free website first. You can then ask for this from the same page.
                  </p>
                )}
              </WayCard>
            ))}
          </div>
        </Section>
      ) : null}
    </>
  );
}

export function WayCard({ option, children }: { option: WayOption; children?: ReactNode }) {
  return (
    <div className="flex flex-col rounded-xl p-4 ring-1 ring-border">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">{option.title}</h3>
        {option.suggested ? <Badge tone="accent">Suggested</Badge> : null}
      </div>
      <p className="mt-1 text-sm text-foreground/80">{option.what_you_get}</p>
      <dl className="mt-3 space-y-1 text-[13px]">
        <div className="flex gap-2">
          <dt className="w-12 shrink-0 text-muted-foreground">Cost</dt>
          <dd>{option.cost}</dd>
        </div>
        <div className="flex gap-2">
          <dt className="w-12 shrink-0 text-muted-foreground">Time</dt>
          <dd>{option.time}</dd>
        </div>
      </dl>
      {children}
    </div>
  );
}
