/** The four things nobody knows yet, each with what our own records say so far. */
import type { ReactNode } from "react";
import { Facts, Loaded, Section } from "@/components/kit";
import { Badge } from "@/components/ui";
import { formatMoney, formatNumber, formatPercent, sentence } from "@/lib/format";
import { Link } from "@/lib/nav";
import { useApi } from "@/lib/queries";
import type { OpenQuestions } from "./types";
import { countryName } from "./words";

const VERDICT: Record<string, { word: string; tone: "good" | "critical" | "neutral" }> = {
  not_enough_data: { word: "Too early to tell", tone: "neutral" },
  holding: { word: "So far, yes", tone: "good" },
  failing: { word: "So far, no", tone: "critical" },
};
const STRUCTURE: Record<string, string> = {
  unreviewed: "No lawyer has looked at it",
  confirmed: "Confirmed by a lawyer",
  rejected: "A lawyer said no",
};

function One({
  title,
  about,
  verdict,
  good,
  needs,
  children,
}: {
  title: string;
  about: string;
  verdict: string;
  good: string;
  needs: string;
  children: ReactNode;
}) {
  const v = VERDICT[verdict] ?? { word: sentence(verdict), tone: "neutral" as const };
  return (
    <Section title={title} subtitle={about} action={<Badge tone={v.tone}>{v.word}</Badge>}>
      {children}
      <p className="mt-3 text-[13px] text-muted-foreground">{good}</p>
      {verdict === "not_enough_data" ? <p className="mt-1 text-[13px] text-muted-foreground">{needs}</p> : null}
    </Section>
  );
}

const share = (n: number | null, none = "Nothing to count yet") => (n == null ? none : formatPercent(n));

export function QuestionsTab() {
  const query = useApi<OpenQuestions>("/api/v1/open-questions");
  return (
    <Loaded query={query}>
      {({ retention: r, small_models: m, village: d, desk_structure: s }) => (
        <div>
          <One
            title="Do businesses stay for years?"
            about="Or do they try it for a few weeks and leave?"
            verdict={r.verdict}
            good="Good means fewer than 5 in 100 leave each month."
            needs="It takes 30 businesses that joined at least 6 months ago to say anything."
          >
            <Facts
              rows={[
                ["Joined 6 months ago or earlier", formatNumber(r.after_6_months.businesses)],
                ["Of those, still paying", share(r.after_6_months.share)],
                ["Leave each month", share(r.after_6_months.monthly_churn)],
                ["Joined 12 months ago or earlier", formatNumber(r.after_12_months.businesses)],
                ["Of those, still paying after a year", share(r.after_12_months.share)],
              ]}
            />
          </One>
          <One
            title="Can small, cheap AI models be trusted with money work?"
            about="Finance, legal, tax, people and planning. Or does that need the big, expensive ones?"
            verdict={m.verdict}
            good="Good means a cheap answer fails its check less than 5 times in 100."
            needs="It takes 200 cheap answers in 90 days to say anything."
          >
            <Facts
              rows={[
                ["Answers in 90 days", formatNumber(m.calls_90_days)],
                ["Given by the cheapest model", formatNumber(m.answered_on_cheapest_rung)],
                ["Of those, failed the check", share(m.cheap_failure_rate)],
                ["Our own models at work on it", formatNumber(m.own_models_live.length)],
              ]}
            />
          </One>
          <One
            title="Do deals made between businesses here bring in real money?"
            about="Deals their AI helpers started in the village."
            verdict={d.verdict}
            good="Good means at least half of the deals both owners sign get paid."
            needs="It takes 10 deals to say anything."
          >
            <Facts
              rows={[
                ["Deals started", formatNumber(d.deals_started)],
                ["Signed by both owners", formatNumber(d.signed_by_both)],
                ["Paid", formatNumber(d.paid)],
                ...Object.entries(d.paid_value_minor).map(
                  ([currency, minor]) => ["Worth", formatMoney(minor, currency)] as [string, string],
                ),
              ]}
            />
          </One>
          <One
            title="Is the way we work with experts allowed in each country?"
            about="We charge for the software, the expert bills the client for their work and answers for what they sign."
            verdict={s.verdict}
            good="Good means a lawyer has confirmed it in every country where an expert works for our clients."
            needs="It takes one country with an expert or a case."
          >
            {s.countries.length ? (
              <ul className="divide-y divide-border text-sm">
                {s.countries.map((c) => (
                  <li key={c.country} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2">
                    <span className="min-w-0">
                      <span className="block font-medium">{countryName(c.country)}</span>
                      <span className="block text-[13px] text-muted-foreground">
                        Experts: {formatNumber(c.verified_professionals)}. Cases so far: {formatNumber(c.engagements)}.
                      </span>
                    </span>
                    <Badge
                      tone={
                        c.serving_without_confirmation ? "critical" : c.structure === "confirmed" ? "good" : "neutral"
                      }
                    >
                      {STRUCTURE[c.structure] ?? sentence(c.structure)}
                    </Badge>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">No country has an expert yet.</p>
            )}
            <p className="mt-3 text-sm">
              <Link
                to={"/desk/professionals" as string}
                search={{ tab: "countries" } as never}
                className="font-medium text-link hover:underline"
              >
                Write down what a lawyer said
              </Link>
            </p>
          </One>
        </div>
      )}
    </Loaded>
  );
}
