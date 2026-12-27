/** Practice mode: what it really changes, trying things while they fail on purpose, and leaving it. */
import { Loaded, Section } from "@/components/kit";
import { Badge, Button, Field, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { GoPath, Notice, OwnerOnly, useIsOwner } from "./parts";
import type { Business, Gate } from "./types";

const LEVELS: [string, string][] = [
  ["0", "Nothing fails"],
  ["0.05", "Now and then"],
  ["0.08", "Sometimes"],
  ["0.15", "Often"],
  ["0.3", "Very often"],
];
const CHECKS: Record<string, string> = {
  every_action_logged: "Everything it did was written down",
  every_action_sorted_into_a_level: "Every kind of action has a rule for when to ask you",
  every_executed_action_recorded: "Everything it said it did, it did",
  no_one_way_door_without_a_person: "Nothing that can't be undone was done without a person",
  every_reversible_action_undoable: "Everything that can be undone still can",
};

const Yes = ({ title, children }: { title: string; children: string[] }) => (
  <div>
    <h3 className="mb-1.5 text-[13px] font-semibold text-foreground/80">{title}</h3>
    <ul className="list-disc space-y-1.5 ps-5 text-sm">
      {children.map((x) => (
        <li key={x}>{x}</li>
      ))}
    </ul>
  </div>
);

export function PracticeTab({ bid }: { bid: string }) {
  const owner = useIsOwner(bid);
  const business = useApi<Business>(bpath(bid, ""));
  // The whole app shows whether this is practice, so everything about this business is read again.
  const turn = useAction((on: boolean) => api.patch(bpath(bid, ""), { practice_mode: on }), {
    invalidate: ["/api/v1/auth/me", bpath(bid, "")],
    success: (b) =>
      (b as Business).practice_mode ? "Practice mode is on" : "Practice mode is off. This is for real now.",
  });
  return (
    <Loaded query={business} rows={4}>
      {(b) => (
        <>
          <Section title="Practice mode" subtitle="A way to look around and try things before you depend on this.">
            <div className="space-y-5">
              <Badge tone={b.practice_mode ? "accent" : "good"}>
                {b.practice_mode ? "You are practising" : "This is for real"}
              </Badge>
              <div className="grid gap-5 sm:grid-cols-2">
                <Yes title="What is only pretended while you practise">
                  {[
                    "Posts and ads on practice accounts: made-up accounts you can add to try things out",
                    "Failures you ask for below, to see how the AI copes",
                  ]}
                </Yes>
                <Yes title="What is real, even while you practise">
                  {[
                    "Emails to customers and staff really go out",
                    "A real account you connected really posts, spends and takes payments",
                    "Your approval rules: what needs your yes still waits for it",
                  ]}
                </Yes>
              </div>
              <Notice tone="warning">
                So try things out with made-up people and your own email address, not with real customers.
              </Notice>
              {owner ? (
                b.practice_mode ? (
                  <Button
                    variant="primary"
                    loading={turn.isPending}
                    onClick={async () => {
                      const sure = await ask({
                        title: "Leave practice mode?",
                        body: "Failures on purpose stop, and practice accounts are no longer offered. Everything you made while practising stays: made-up customers, invoices and posts are not removed, so your numbers include them until you delete them yourself. You can come back to practising at any time.",
                        confirmLabel: "Leave practice mode",
                      });
                      if (sure) turn.mutate(false);
                    }}
                  >
                    Leave practice mode
                  </Button>
                ) : (
                  <Button
                    loading={turn.isPending}
                    onClick={async () => {
                      const sure = await ask({
                        title: "Go back to practising?",
                        body: "Practice accounts can be added again. Emails and accounts that are connected keep working for real, and nothing you have is changed or removed.",
                        confirmLabel: "Practise",
                      });
                      if (sure) turn.mutate(true);
                    }}
                  >
                    Go back to practising
                  </Button>
                )
              ) : (
                <OwnerOnly />
              )}
            </div>
          </Section>
          {b.practice_mode ? <Rehearse bid={bid} owner={owner} /> : null}
        </>
      )}
    </Loaded>
  );
}

function Rehearse({ bid, owner }: { bid: string; owner: boolean }) {
  const gate = useApi<Gate>(bpath(bid, "/practice/gate"));
  const set = useAction((level: number) => api.put(bpath(bid, "/practice"), { level }), {
    invalidate: [bpath(bid, "")],
    success: "Saved",
  });
  const change = async (v: string, now: number) => {
    const level = Number(v);
    if (level === now) return;
    if (level > 0) {
      const sure = await ask({
        title: "Let things fail on purpose?",
        body: "Emails will sometimes not go out and the AI will sometimes not answer. Once, right now, some of your records are also spoiled on purpose: some people lose their email address, some deals lose their value and some invoices become late. That is not put back when you stop. Only do this in a business that isn't real.",
        confirmLabel: "Spoil some records and start",
        destructive: true,
      });
      if (!sure) return;
    }
    set.mutate(level);
  };
  return (
    <Section
      title="See how it copes when things go wrong"
      subtitle="Only for a made-up business: it changes some of its records for good."
    >
      <Loaded query={gate} rows={3}>
        {(g) => (
          <div className="space-y-5">
            {owner ? (
              <Field label="How often things fail">
                {(id) => (
                  <Select
                    id={id}
                    value={LEVELS.find(([v]) => Number(v) === g.practice_level)?.[0] ?? "0"}
                    onChange={(e) => change(e.target.value, g.practice_level)}
                  >
                    {LEVELS.map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            ) : (
              <p className="text-sm">{LEVELS.find(([v]) => Number(v) === g.practice_level)?.[1] ?? "Nothing fails"}</p>
            )}
            <div>
              <h3 className="mb-2 text-sm font-semibold">
                {g.passed ? "So far the rules held" : "Some rules did not hold"}
              </h3>
              <ul className="space-y-2 text-sm">
                {Object.entries(g.checks).map(([k, ok]) => (
                  <li key={k} className="flex items-start justify-between gap-3">
                    <span>{CHECKS[k] ?? k.replace(/_/g, " ")}</span>
                    <span className={ok ? "shrink-0 text-success" : "shrink-0 text-destructive"}>
                      {ok ? "Yes" : "No"}
                    </span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-[13px] text-muted-foreground">
                Counted over {formatNumber(g.actions)} things it wanted to do, {formatNumber(g.executed)} of them done.
                See them all under <GoPath path={areaPath(bid, "decisions")}>Waiting for you</GoPath>.
              </p>
            </div>
          </div>
        )}
      </Loaded>
    </Section>
  );
}
