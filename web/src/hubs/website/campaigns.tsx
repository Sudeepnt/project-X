/** Campaign pages: one page with one form, for an offer, a guide or a waiting list, tested in up to four versions. */
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { DataTable, FormSheet, Loaded, Section, useParam } from "@/components/kit";
import { Button, EmptyState, Field, Input, Select, Sheet, Skeleton, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatNumber, formatPercent } from "@/lib/format";
import { gpath, useAction, useApi } from "@/lib/queries";
import { CopyButton, Fold, Notice, Out, Pill } from "./parts";
import type { Campaign, Variant } from "./types";
import { campaignHint, campaignKind, campaignWord, fieldWord } from "./words";

const base = (bid: string) => gpath(bid, "/landing-pages");

export function CampaignsTab({ bid }: { bid: string }) {
  const q = useApi<{ items: Campaign[]; kinds: string[] }>(base(bid));
  const [open, setOpen] = useParam("campaign");
  const [adding, setAdding] = useState(false);
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      New campaign page
    </Button>
  );
  return (
    <Loaded query={q}>
      {(data) => (
        <>
          <Section
            title="Campaign pages"
            subtitle="A campaign page is one page with one form, apart from your website: for an offer, a free guide or a waiting list."
            action={data.items.length ? add : undefined}
            flush
          >
            <DataTable
              label="Campaign pages"
              rows={data.items}
              rowKey={(c) => c.id}
              onRowClick={(c) => setOpen(c.id)}
              columns={[
                {
                  header: "Page",
                  cell: (c) => (
                    <span>
                      <span className="font-medium">{c.title}</span>
                      <span className="block text-xs text-muted-foreground">{campaignKind(c.kind)}</span>
                    </span>
                  ),
                },
                { header: "State", cell: (c) => <Pill word={campaignWord(c.status)} /> },
                { header: "Seen", cell: (c) => formatNumber(c.views), align: "right" },
                { header: "Signed up", cell: (c) => formatNumber(c.submissions), align: "right" },
                {
                  header: "Share who signed up",
                  cell: (c) => (c.conversion_rate == null ? "Too early" : formatPercent(c.conversion_rate)),
                  align: "right",
                  wide: true,
                },
              ]}
              empty={
                <EmptyState
                  title="No campaign pages yet"
                  body="Make one when you have something to offer: people leave their details, and they land in your list of people."
                  action={add}
                />
              }
            />
          </Section>
          <NewCampaign
            bid={bid}
            kinds={data.kinds ?? []}
            open={adding}
            onClose={() => setAdding(false)}
            onMade={setOpen}
          />
          <CampaignSheet bid={bid} id={open ?? null} onClose={() => setOpen(null)} />
        </>
      )}
    </Loaded>
  );
}

function NewCampaign({
  bid,
  kinds,
  open,
  onClose,
  onMade,
}: {
  bid: string;
  kinds: string[];
  open: boolean;
  onClose: () => void;
  onMade: (id: string) => void;
}) {
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState("");
  const chosen = kind || kinds[0] || "";
  const make = useAction(
    () => api.post<Campaign>(base(bid), { title: title.trim(), ...(chosen ? { kind: chosen } : {}) }),
    {
      invalidate: [base(bid)],
      success: "Page made as a draft",
      onSuccess: (c) => {
        setTitle("");
        onClose();
        onMade(c.id);
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="New campaign page"
      subtitle="It starts as a draft with ready-made words you can change."
      submit="Make the page"
      pending={make.isPending}
      disabled={!title.trim()}
      onSubmit={() => make.mutate()}
    >
      <Field label="What is it for?" hint="Your own name for it. Its address is made from this.">
        {(id) => <Input id={id} autoFocus maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <Field label="Kind of page" hint={campaignHint(chosen)}>
        {(id) => (
          <Select id={id} value={chosen} onChange={(e) => setKind(e.target.value)}>
            {kinds.map((k) => (
              <option key={k} value={k}>
                {campaignKind(k)}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ one campaign page */

function testSay(c: Campaign): string | null {
  const e = c.experiment;
  if (!e || c.variants.length < 2) return null;
  if (e.status === "winner" && e.leader) return `Version ${e.leader} is winning. You can keep only that one.`;
  if (e.status === "no_clear_winner") return "No clear winner: the versions do about as well as each other.";
  return e.min_views_per_variant
    ? `Still collecting: each version needs ${e.min_views_per_variant} views before one can be called better.`
    : "Still collecting: too few people have seen each version.";
}

function CampaignSheet({ bid, id, onClose }: { bid: string; id: string | null; onClose: () => void }) {
  const q = useApi<Campaign>(id ? `${base(bid)}/${id}` : null);
  const c = q.data;
  const again = { invalidate: [base(bid)] };
  const live = useAction(() => api.post(`${base(bid)}/${id}/publish`), { ...again, success: "The page is live" });
  const off = useAction(() => api.post(`${base(bid)}/${id}/unpublish`), {
    ...again,
    success: "The page is offline",
  });
  const isLive = c?.status === "published";
  return (
    <Sheet
      open={!!id}
      onOpenChange={(o) => !o && onClose()}
      title={c?.title ?? "Campaign page"}
      subtitle={c ? campaignKind(c.kind) : undefined}
      footer={
        c ? (
          isLive ? (
            <Button loading={off.isPending} onClick={() => off.mutate()}>
              Take offline
            </Button>
          ) : (
            <>
              <span className="me-auto self-center text-[13px] text-muted-foreground">
                Goes live right away, without a request.
              </span>
              <Button variant="primary" loading={live.isPending} onClick={() => live.mutate()}>
                Put live
              </Button>
            </>
          )
        ) : undefined
      }
    >
      {q.error ? (
        <Notice tone="warning">This page could not be opened. It may have been removed.</Notice>
      ) : !c ? (
        <Skeleton className="h-64" />
      ) : (
        <div className="space-y-5">
          <div className="rounded-xl bg-muted px-4 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <Pill word={campaignWord(c.status)} />
              <span className="text-[13px] text-foreground/80 tabular">
                {formatNumber(c.views)} seen, {formatNumber(c.submissions)} signed up
              </span>
            </div>
            <p className="mt-1.5 flex flex-wrap items-center gap-x-2 text-[13px]">
              {isLive ? (
                <Out href={c.public_url} className="break-all text-[13px]">
                  {c.public_url.replace(/^https?:\/\//, "")}
                </Out>
              ) : (
                <span className="break-all text-muted-foreground">{c.public_url.replace(/^https?:\/\//, "")}</span>
              )}
              <CopyButton text={c.public_url} label="Copy address" />
            </p>
            {testSay(c) ? <p className="mt-1.5 text-[13px] text-foreground/80">{testSay(c)}</p> : null}
          </div>
          <TitleForm bid={bid} c={c} />
          {c.variants.map((v) => (
            <VersionForm key={v.key} bid={bid} c={c} v={v} />
          ))}
          <AddVersion bid={bid} c={c} />
          <Fold title="The form" hint="What you ask people for, and what happens after they sign up.">
            <FormSettings bid={bid} c={c} />
          </Fold>
        </div>
      )}
    </Sheet>
  );
}

function TitleForm({ bid, c }: { bid: string; c: Campaign }) {
  const [title, setTitle] = useState(c.title);
  useEffect(() => setTitle(c.title), [c.title]);
  const save = useAction(() => api.patch(`${base(bid)}/${c.id}`, { title: title.trim() }), {
    invalidate: [base(bid)],
    success: "Name saved",
  });
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (title.trim() && title.trim() !== c.title) save.mutate();
      }}
    >
      <Field label="Your name for this page" className="min-w-0 flex-1 basis-56">
        {(id) => <Input id={id} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <Button type="submit" loading={save.isPending} disabled={!title.trim() || title.trim() === c.title}>
        Save name
      </Button>
    </form>
  );
}

const lines = (text: string) =>
  text
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);

function VersionForm({ bid, c, v }: { bid: string; c: Campaign; v: Variant }) {
  const [headline, setHeadline] = useState(v.content.headline ?? "");
  const [sub, setSub] = useState(v.content.subheadline ?? "");
  const [bullets, setBullets] = useState((v.content.bullets ?? []).join("\n"));
  const [cta, setCta] = useState(v.content.cta_label ?? "");
  const [thanks, setThanks] = useState(v.content.thank_you ?? "");
  const save = useAction(
    () =>
      api.put(`${base(bid)}/${c.id}/variants/${v.key}`, {
        // Keep whatever else the version holds: only the boxes shown here are replaced.
        content: {
          ...v.content,
          headline,
          subheadline: sub,
          bullets: lines(bullets),
          cta_label: cta,
          thank_you: thanks,
        },
        weight: v.weight,
      }),
    { invalidate: [base(bid)], success: c.variants.length > 1 ? `Version ${v.key} saved` : "Words saved" },
  );
  const many = c.variants.length > 1;
  return (
    <form
      className="space-y-3 rounded-xl p-4 ring-1 ring-border"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold">{many ? `Version ${v.key}` : "The words on the page"}</h3>
        {many ? (
          <span className="text-xs text-muted-foreground tabular">
            {formatNumber(v.views)} seen, {formatNumber(v.conversions)} signed up
            {v.conversion_rate == null ? "" : ` (${formatPercent(v.conversion_rate)})`}
          </span>
        ) : null}
      </div>
      <Field label="Headline">
        {(id) => <Input id={id} maxLength={200} value={headline} onChange={(e) => setHeadline(e.target.value)} />}
      </Field>
      <Field label="Line under the headline">
        {(id) => <Textarea id={id} rows={2} value={sub} onChange={(e) => setSub(e.target.value)} />}
      </Field>
      <Field label="Short points" hint="One on each line.">
        {(id) => <Textarea id={id} rows={3} value={bullets} onChange={(e) => setBullets(e.target.value)} />}
      </Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Words on the button">
          {(id) => <Input id={id} maxLength={60} value={cta} onChange={(e) => setCta(e.target.value)} />}
        </Field>
        <Field label="Thank-you words">
          {(id) => <Input id={id} value={thanks} onChange={(e) => setThanks(e.target.value)} />}
        </Field>
      </div>
      <div className="flex justify-end">
        <Button type="submit" loading={save.isPending} disabled={!headline.trim()}>
          {many ? `Save version ${v.key}` : "Save words"}
        </Button>
      </div>
    </form>
  );
}

function AddVersion({ bid, c }: { bid: string; c: Campaign }) {
  const taken = new Set(c.variants.map((v) => v.key));
  const next = ["A", "B", "C", "D"].find((k) => !taken.has(k));
  const from = c.variants[0];
  const add = useAction(
    () => api.put(`${base(bid)}/${c.id}/variants/${next}`, { content: from?.content ?? {}, weight: 1 }),
    { invalidate: [base(bid)], success: `Version ${next} added. Change its words, then save it.` },
  );
  if (!next || !from) {
    return <p className="text-[13px] text-muted-foreground">Four versions is the most a page can test at once.</p>;
  }
  return (
    <div>
      <Button
        size="sm"
        icon={<Plus className="size-3.5" aria-hidden />}
        loading={add.isPending}
        onClick={() => add.mutate()}
      >
        Add a version to test
      </Button>
      <p className="mt-1.5 text-xs text-muted-foreground">
        Visitors are split between the versions, each person always seeing the same one. A version cannot be removed
        once added.
      </p>
    </div>
  );
}

const ASKABLE = ["name", "company", "phone", "message"];

function FormSettings({ bid, c }: { bid: string; c: Campaign }) {
  const s = c.settings ?? {};
  const [fields, setFields] = useState<string[]>(s.fields ?? ["email"]);
  const [consent, setConsent] = useState(s.consent_text ?? "");
  const [confirm, setConfirm] = useState(!!s.double_opt_in);
  const [redirect, setRedirect] = useState(s.redirect_url ?? "");
  const save = useAction(
    () =>
      api.patch(`${base(bid)}/${c.id}`, {
        settings: {
          fields: ["email", ...fields.filter((f) => f !== "email")],
          consent_text: consent,
          double_opt_in: confirm,
          redirect_url: redirect.trim(),
        },
      }),
    { invalidate: [base(bid)], success: "Form saved" },
  );
  const toggle = (f: string) => setFields(fields.includes(f) ? fields.filter((x) => x !== f) : [...fields, f]);
  // A box the server knows and this screen does not is still shown, so it is never dropped by a save.
  const boxes = [...new Set([...ASKABLE, ...fields.filter((f) => f !== "email")])];
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <fieldset>
        <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">Ask for (email is always asked)</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {boxes.map((f) => (
            <label key={f} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={fields.includes(f)}
                onChange={() => toggle(f)}
                className="size-4 accent-primary"
              />
              {fieldWord(f)}
            </label>
          ))}
        </div>
      </fieldset>
      <Field label="The sentence people agree to" hint="Shown next to the tick box on the form.">
        {(id) => <Textarea id={id} rows={2} value={consent} onChange={(e) => setConsent(e.target.value)} />}
      </Field>
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-sm font-medium">Ask people to confirm by email</p>
          <p className="text-[13px] text-muted-foreground">
            They get one email with a link, and are added only after they press it.
          </p>
        </div>
        <Switch checked={confirm} onCheckedChange={setConfirm} label="Ask people to confirm by email" />
      </div>
      <Field
        label="Send people here afterwards"
        hint="A full address starting with https://. Leave empty to show your thank-you words."
      >
        {(id) => (
          <Input
            id={id}
            inputMode="url"
            autoCapitalize="none"
            spellCheck={false}
            value={redirect}
            onChange={(e) => setRedirect(e.target.value)}
          />
        )}
      </Field>
      <div className="flex justify-end">
        <Button type="submit" loading={save.isPending}>
          Save form
        </Button>
      </div>
    </form>
  );
}
