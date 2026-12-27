/** The two bigger ways to get a website: have AI rewrite it (cost agreed first), or ask an agency through the desk. */
import { Sparkles, Users } from "lucide-react";
import { useState } from "react";
import { FormSheet, Section } from "@/components/kit";
import { Button, Field, Input, Textarea } from "@/components/ui";
import { recordPath } from "@/hubs/registry";
import { api, errorMessage } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { sitePath as siteApi, sitesPath } from "./data";
import { WayCard } from "./first-site";
import { Go, Notice, Pill } from "./parts";
import type { DeskRequest, Site, WayOption, Ways } from "./types";
import { deskWord } from "./words";

export function More({ bid, site, ways }: { bid: string; site: Site; ways?: Ways }) {
  const [open, setOpen] = useState<string | null>(null);
  const options = (ways?.options ?? []).filter((o) => !o.free);
  const ai = options.find((o) => o.way === "advanced");
  if (!options.length && !site.desk_request_id) return null;
  return (
    <Section title="Want more than the free site?" subtitle={ways?.notes}>
      {site.desk_request_id ? <AgencyRequest bid={bid} id={site.desk_request_id} /> : null}
      <div className="grid gap-3 md:grid-cols-2">
        {options.map((o) => (
          <WayCard key={o.way} option={o}>
            <div className="mt-3">
              {o.way === "advanced" ? (
                <Button onClick={() => setOpen("advanced")} icon={<Sparkles className="size-4" aria-hidden />}>
                  Have AI rewrite it
                </Button>
              ) : o.way === "human" ? (
                <Button onClick={() => setOpen("human")} icon={<Users className="size-4" aria-hidden />}>
                  {site.desk_request_id ? "Ask again" : "Ask an agency"}
                </Button>
              ) : null}
            </div>
          </WayCard>
        ))}
      </div>
      <AiSheet bid={bid} site={site} option={ai} open={open === "advanced"} onClose={() => setOpen(null)} />
      <AgencySheet bid={bid} site={site} open={open === "human"} onClose={() => setOpen(null)} />
    </Section>
  );
}

/** Where the request stands, one sentence per case. A state the desk adds later still gets a true sentence. */
function agencySay(r: DeskRequest): string {
  const quote = r.quote?.amount_minor && r.quote.currency ? formatMoney(r.quote.amount_minor, r.quote.currency) : null;
  if (r.status === "open") return "They reply with a price and a date. Nothing is paid until you accept.";
  if (r.status === "quoted" && quote) return `Their quote is ${quote}. Nothing is paid until you accept.`;
  if (r.status === "accepted") return "You accepted their quote. They are building it.";
  if (r.status === "signed_off" || r.status === "filed") return "They have finished.";
  if (r.status === "cancelled" || r.status === "ended" || r.status === "returned")
    return "This request is closed. You can ask again.";
  return quote ? `Their quote is ${quote}.` : "It is with our desk.";
}

function AgencyRequest({ bid, id }: { bid: string; id: string }) {
  const { data } = useApi<DeskRequest>(bpath(bid, `/desk/requests/${id}`));
  if (!data) return null;
  const to = recordPath(bid, "desk_request", id);
  return (
    <Notice>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="font-medium text-foreground">You asked an agency: {data.title}</span>
        <Pill word={deskWord(data.status)} />
      </div>
      <p className="mt-1">
        {agencySay(data)} {to ? <Go to={to}>Open the request</Go> : null}
      </p>
    </Notice>
  );
}

function AiSheet({
  bid,
  site,
  option,
  open,
  onClose,
}: {
  bid: string;
  site: Site;
  option?: WayOption;
  open: boolean;
  onClose: () => void;
}) {
  const [brief, setBrief] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const top = option?.cost_usd?.[1] ?? null;
  // The server names this estimate in US dollars (cost_usd), whatever the business's own currency is.
  const upTo = top == null ? null : formatMoney(Math.round(top * 100), "USD");
  const build = useAction(
    () => {
      setFailed(null);
      return api
        .post<Site>(siteApi(bid, site.id, "/advanced"), { brief: brief.trim(), confirm_cost_usd: top })
        .catch((e) => {
          setFailed(errorMessage(e));
          throw e;
        });
    },
    {
      invalidate: [sitesPath(bid)],
      success: "Your new draft is ready. Read it before you put it live.",
      onSuccess: () => {
        setBrief("");
        setAgreed(false);
        onClose();
      },
    },
  );
  const short = brief.trim().length < 10;
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Have AI rewrite your website"
      subtitle="It writes new pages and a layout from what you ask. The result is a draft: nothing goes live until you say so."
      submit={build.isPending ? "Writing your pages" : "Start"}
      pending={build.isPending}
      disabled={short || !agreed}
      onSubmit={() => build.mutate()}
    >
      <Field
        label="What should it say and feel like?"
        hint={
          short
            ? "A sentence or two is enough: who it is for, the tone, what must be on it."
            : `${brief.length} of 4000`
        }
      >
        {(id) => (
          <Textarea id={id} rows={6} maxLength={4000} value={brief} onChange={(e) => setBrief(e.target.value)} />
        )}
      </Field>
      {option ? (
        <Notice>
          <p>
            <span className="font-medium text-foreground">Cost: </span>
            {option.cost}
          </p>
          <p className="mt-1">
            <span className="font-medium text-foreground">Time: </span>
            {option.time}
          </p>
        </Notice>
      ) : null}
      <label className="flex items-start gap-2.5 text-sm">
        <input
          type="checkbox"
          checked={agreed}
          onChange={(e) => setAgreed(e.target.checked)}
          className="mt-0.5 size-4 accent-primary"
        />
        <span>{upTo ? `I agree to spend up to ${upTo} on this.` : "I agree to the cost shown above."}</span>
      </label>
      <p className="text-[13px] text-muted-foreground">
        It replaces every page in your draft with new ones. The website visitors see stays as it is.
      </p>
      {build.isPending ? (
        <Notice>Writing your pages. This can take a few minutes: keep this page open.</Notice>
      ) : failed ? (
        <Notice tone="warning">
          <span className="font-medium">It did not work this time. </span>
          {failed}
        </Notice>
      ) : null}
    </FormSheet>
  );
}

function AgencySheet({ bid, site, open, onClose }: { bid: string; site: Site; open: boolean; onClose: () => void }) {
  const [brief, setBrief] = useState("");
  const [budget, setBudget] = useState("");
  const [deadline, setDeadline] = useState("");
  const send = useAction(
    () =>
      api.post(siteApi(bid, site.id, "/agency"), {
        brief: brief.trim(),
        budget: budget.trim(),
        deadline: deadline.trim(),
      }),
    {
      invalidate: [sitesPath(bid), bpath(bid, "/desk")],
      success: "Sent to our desk. They reply with a quote.",
      onSuccess: () => {
        setBrief("");
        setBudget("");
        setDeadline("");
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Ask a web agency"
      subtitle="Your brief goes to a vetted agency through our desk. They quote, you choose. Nothing is paid until you accept."
      submit="Send to the desk"
      pending={send.isPending}
      disabled={brief.trim().length < 10}
      onSubmit={() => send.mutate()}
    >
      <Field label="What do you want built?" hint="What the site must do, examples you like, what you already have.">
        {(id) => (
          <Textarea id={id} rows={6} maxLength={4000} value={brief} onChange={(e) => setBrief(e.target.value)} />
        )}
      </Field>
      <Field label="Budget" hint="Leave empty to ask for a quote.">
        {(id) => <Input id={id} maxLength={100} value={budget} onChange={(e) => setBudget(e.target.value)} />}
      </Field>
      <Field label="Wanted by" hint="A date, or something like: end of next month.">
        {(id) => <Input id={id} maxLength={100} value={deadline} onChange={(e) => setDeadline(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}
