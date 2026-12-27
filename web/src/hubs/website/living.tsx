/** The living site: the website remembers each visitor and leads them back to what they looked at. */
import { Clock, EyeOff, MessageSquareQuote, ShieldCheck, Sparkles } from "lucide-react";
import type { ReactNode } from "react";
import { Loaded, Stat, Stats, useTab } from "@/components/kit";
import { Button, Card, Segmented, Switch } from "@/components/ui";
import { formatNumber } from "@/lib/format";
import { useApi } from "@/lib/queries";
import { publicAddress, sitePath, useLive, useLivePatch } from "./data";
import { NumbersView } from "./living-numbers";
import { PeopleWhoWrote } from "./living-people";
import { PreviewSection } from "./living-preview";
import { PrivacyView } from "./living-privacy";
import { WordsSection } from "./living-words";
import { OutButton, Pill, WaitingNote } from "./parts";
import type { LiveState, Numbers, Site } from "./types";
import { liveWord } from "./words";

const VIEWS = ["see", "results", "privacy"] as const;

export function LivingTab({ bid, site }: { bid: string; site: Site }) {
  const live = useLive(bid, site.id);
  return <Loaded query={live}>{(state) => <Living bid={bid} site={site} state={state} />}</Loaded>;
}

function Living({ bid, site, state }: { bid: string; site: Site; state: LiveState }) {
  const [view, setView] = useTab(VIEWS, "view");
  return (
    <>
      <TopCard bid={bid} site={site} state={state} />
      <Glance bid={bid} site={site} />
      <div className="mb-5 flex justify-center sm:justify-start">
        <Segmented
          value={view}
          onChange={setView}
          options={[
            { value: "see", label: "What they see" },
            { value: "results", label: "Results" },
            { value: "privacy", label: "Privacy" },
          ]}
        />
      </div>
      {view === "see" ? (
        <>
          <PreviewSection bid={bid} site={site} state={state} />
          <WordsSection bid={bid} site={site} state={state} />
        </>
      ) : view === "results" ? (
        <>
          <NumbersView bid={bid} site={site} state={state} onPrivacy={() => setView("privacy")} />
          <PeopleWhoWrote bid={bid} site={site} />
        </>
      ) : (
        <PrivacyView bid={bid} site={site} state={state} />
      )}
    </>
  );
}

/* ------------------------------------------------------------------ the switch */

function TopCard({ bid, site, state }: { bid: string; site: Site; state: LiveState }) {
  const [, setTab] = useTab(["site"]);
  const patch = useLivePatch(bid, site.id);
  const waiting =
    state.pending_decision_id ?? (state.state === "waiting_for_words" ? state.decision?.decision_id : null);
  const notLive = state.state === "not_published";
  const address = publicAddress(site);
  const turn = (on: boolean) => patch.mutate({ on });
  return (
    <Card className="mb-5 overflow-hidden">
      <div className="p-5 sm:p-6">
        <div className="flex flex-wrap items-start gap-4">
          <span className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-accent text-link">
            <Sparkles className="size-6" aria-hidden />
          </span>
          <div className="min-w-0 flex-1 basis-64">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-[19px] font-semibold tracking-[-0.02em]">A website that remembers each visitor</h2>
              <Pill word={liveWord(state.state)} />
            </div>
            <p className="mt-1 max-w-2xl text-sm text-foreground/80">
              It notices which of your services a visitor reads about. When they come back it welcomes them, puts that
              service first and offers one button to ask about it. After they write to you, it stops asking and says
              thank you.
            </p>
          </div>
        </div>

        <div className="mt-5 flex flex-wrap items-center justify-between gap-x-6 gap-y-3 rounded-xl bg-muted px-4 py-3.5">
          <div className="min-w-0 flex-1 basis-64">
            <p className="text-sm font-medium">Remember visitors and lead them back to what they looked at</p>
            <p className="mt-0.5 text-[13px] text-foreground/80" aria-live="polite">
              {state.say}
            </p>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-[13px] font-medium text-foreground/80">{state.on ? "On" : "Off"}</span>
            <Switch
              checked={state.on}
              onCheckedChange={turn}
              disabled={notLive || patch.isPending}
              label="Remember visitors and lead them back to what they looked at"
            />
          </div>
        </div>

        {notLive ? (
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button variant="primary" onClick={() => setTab("site")}>
              Put your website live first
            </Button>
            <span className="text-[13px] text-muted-foreground">
              The living site works on the pages you have put live.
            </span>
          </div>
        ) : null}
        {waiting ? (
          <div className="mt-4">
            <WaitingNote bid={bid} id={waiting}>
              {state.ready
                ? "The new words reach visitors when you say yes. Until then they see the words you approved before."
                : "The living site starts when you say yes to its words."}
            </WaitingNote>
          </div>
        ) : null}
        {!notLive && address ? (
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <OutButton href={address}>Open your website</OutButton>
            <span className="text-[13px] text-muted-foreground">
              Read about a service there, then come back to it: you will see it greet you.
            </span>
          </div>
        ) : null}
      </div>

      <div className="grid gap-px border-t border-border bg-border sm:grid-cols-2 lg:grid-cols-4">
        <Pledge icon={<Clock className="size-4" aria-hidden />} title="Never rushes anyone">
          No countdowns, no "only two left", no "five people are looking".
        </Pledge>
        <Pledge icon={<ShieldCheck className="size-4" aria-hidden />} title="Never invents a number">
          A line holds no number and no price. Prices stay on your pages, the same for everyone.
        </Pledge>
        <Pledge icon={<MessageSquareQuote className="size-4" aria-hidden />} title="Only words you approved">
          A line reaches a visitor only after you said yes to it, word for word.
        </Pledge>
        <Pledge icon={<EyeOff className="size-4" aria-hidden />} title="Easy to refuse">
          A visitor can hide a line for good, read what is remembered, and be forgotten at once.
        </Pledge>
      </div>
    </Card>
  );
}

function Pledge({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <div className="bg-card px-5 py-4">
      <p className="flex items-center gap-2 text-[13px] font-medium">
        <span className="text-success">{icon}</span>
        {title}
      </p>
      <p className="mt-1 text-[13px] text-muted-foreground">{children}</p>
    </div>
  );
}

/* ------------------------------------------------------------------ the last thirty days, at a glance */

function Glance({ bid, site }: { bid: string; site: Site }) {
  const { data } = useApi<Numbers>(sitePath(bid, site.id, "/live/numbers?days=30"));
  const t = data?.totals;
  return (
    <div className="mb-5">
      <Stats className="mb-2">
        <Stat label="Visitors, last 30 days" value={formatNumber(t?.visitors)} />
        <Stat label="Visits that were a come-back" value={formatNumber(t?.returning)} />
        <Stat label="Wrote to you" value={formatNumber(t?.enquiries)} tone={t?.enquiries ? "good" : undefined} />
        <Stat label="Remembered right now" value={formatNumber(data?.remembered_now)} />
      </Stats>
      <p className="px-1 text-xs text-muted-foreground">
        Counts only browsers that let the site remember them. People who said no are not counted as visitors.
      </p>
    </div>
  );
}
