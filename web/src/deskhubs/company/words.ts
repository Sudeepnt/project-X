import { sentence } from "@/lib/format";

export const STAGES = "/api/v1/platform/stages";
export const CLIENTS = "/api/v1/bench/clients";

/** The ledger's dollar amounts arrive as whole dollars with cents; the money format wants cents. */
export const cents = (dollars: number): number => Math.round(dollars * 100);

/** Each check the server reads from the records, as a person would say it. Unknown ones are shown as they come. */
const CHECK: Record<string, string> = {
  event_ledger_and_policy_engine: "Everything is recorded, and every action has a rule",
  one_way_doors_stop_for_a_person: "Nothing that can't be taken back happens without a person",
  reminders_and_calendar_run_by_themselves: "Reminders and the calendar run by themselves",
  practice_company: "A practice business can be run with things going wrong on purpose",
  company_zero_named: "We have chosen which business is our own",
  practice_gate_passed: "Our own business kept every rule while things went wrong on purpose",
  content_sponsor_and_billing_packs: "The work for content, sponsors and billing is built",
  a_verifier_for_each: "Each of those proves its result from the records",
  content_sponsor_and_billing_loops_closed: "All three run from start to finish by themselves",
  memory_of_cases: "It remembers past cases",
  weekly_playbook_update: "It improves its own steps each week",
  every_module_has_a_pack: "Every department has work it can do",
  change_detector_and_forecast_checks: "It notices changes and checks its own forecasts",
  every_loop_closed: "Every kind of work runs from start to finish by itself",
  desk_has_tax_and_legal_professionals: "There is a tax expert and a lawyer to call on",
  desk_structure_confirmed_where_it_serves: "A lawyer has confirmed how we work in each country",
  scorecard_and_weekly_review_live: "The weekly review runs",
  public_dashboard_live: "Our own numbers are public",
  forecasts_on_proposals: "Proposals say what they expect to change",
  security_audit_done: "An outside firm has checked our security",
  "10_customers_onboarded_in_under_an_hour": "Ten businesses were set up in under an hour each",
  router_escalates_on_failed_checks: "A failed answer goes to a bigger AI model",
  cost_view_per_business: "We can see what AI costs for each business",
  own_models_for_three_task_types: "Our own models do three kinds of work",
  member_cards_matching_offers_deal_room: "Businesses can find each other and make a deal",
  verified_members: "Enough checked businesses have joined",
  deals_closed_between_members: "Businesses here have closed a deal with each other",
  partner_pack_kit: "Partners can build skills",
  marketplace: "Businesses can add a partner's skill",
  partner_signals: "A partner's own system can report to us",
  prediction_model: "It predicts what will happen next",
  partner_packs_published: "A partner's skill is on offer",
  country_packs_live: "A country's tax rules are on offer from a partner",
  three_profitable_months_in_a_row: "Three months in a row made a profit",
  founder_time_under_20_minutes_a_day: "It takes under 20 minutes of a person's time a day",
  no_rescues: "Nobody had to step in to rescue it in 90 days",
};
export const checkWord = (key: string): string => CHECK[key] ?? sentence(key);

const FACT: Record<string, string> = {
  outside_businesses: "Businesses besides our own",
  onboarded: "Fully set up",
  under_an_hour: "Set up in under an hour",
  cases: "Cases remembered",
  verified_members: "Checked businesses in the village",
  closed_deals: "Deals signed and paid",
  professionals: "Checked experts",
  countries_without_confirmed_structure: "Countries no lawyer has confirmed",
  loops_not_closed: "Not running by themselves yet",
  trained_tasks: "Kinds of work our own models do",
  partner_packs: "Partner skills on offer",
  country_packs: "Countries on offer",
};
export const factWord = (key: string): string => FACT[key] ?? sentence(key);

const FEE: Record<string, string> = {
  desk_review: "Expert checks",
  desk_managed: "Work managed with an expert",
  desk_takeover: "Work an expert took over",
  village_fee: "Deals between businesses",
  marketplace: "Partner skills",
};
export const feeWord = (key: string): string => FEE[key] ?? sentence(key);

export function countryName(code: string): string {
  try {
    return new Intl.DisplayNames(undefined, { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}

const STEP: Record<string, string> = {
  "The spine": "The foundations",
  "One closed loop": "One kind of work, from start to finish",
  "The village": "Businesses that deal with each other",
  Scale: "Growing with partners",
};
export const stepWord = (title: string): string => STEP[title] ?? title;
