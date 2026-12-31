"""Packs and the twelve loops (blueprint §4 and §5).

A module is a department; a pack is one job inside it that closes its own small loop. Every pack has the same
seven parts, so anyone (partners later) can build one:

1. Playbook: the step-by-step procedure, as code and a checklist, not left to the model's mood.
2. Tools: the apps it may touch, each with the narrowest permission that works.
3. Policy: its action types, each sorted by the policy engine (run, run and tell, ask first, never).
4. Verifier: proof that the outcome happened, read from the records (the ledger), never from the agent's claim.
5. Memory: the past cases for this business that the pack recalls before acting.
6. Handshake: which licensed professional is called in, and when.
7. Version: a number, a change log and the tests it must pass. A new version drops its actions one level.

A loop is closed only when all four are true: it starts without a human remembering (a registered trigger), it
ends in a measured outcome, the outcome is in the permanent record, and the result changes the next run (memory
or earned autonomy moved). `loop_status` checks each from one business's records.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.memory.models import MemoryCase
from projectx.spine.policy.actions import ActionType, all_actions
from projectx.spine.policy.levels import Level
from projectx.spine.policy.models import AutonomyState


@dataclass(frozen=True)
class Loop:
    key: str
    title: str
    starts_when: str
    closed_when: str
    triggers: tuple[str, ...]  # schedules, job kinds or subscribed events that start it without anyone remembering


@dataclass(frozen=True)
class Proof:
    """An outcome event in the ledger, optionally with fields that must match (e.g. a deal that was won)."""

    event: str
    where: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Pack:
    key: str
    module: str
    title: str
    loop: str
    playbook: tuple[str, ...]
    tools: tuple[str, ...]
    proofs: tuple[Proof, ...]  # the verifier: what the records must show
    graded_by: str
    version: str
    changelog: tuple[tuple[str, str], ...]
    tests: tuple[str, ...]  # tests/<file>.py::<test> that must pass for this version to ship
    handshake: str | None = None  # the kind of professional (spine.desk KINDS)
    claims_from: tuple[str, ...] = ()  # event types counted as "the agent says it did the work", besides actions
    memory_tags: tuple[str, ...] = field(default=())

    def actions(self) -> list[ActionType]:
        return [a for a in all_actions() if a.pack == self.key]


LOOPS: dict[str, Loop] = {
    loop.key: loop
    for loop in (
        Loop(
            "stranger_to_lead",
            "Stranger to lead",
            "Someone who has never heard of the business exists",
            "They ask to talk, and the source that brought them is credited",
            ("gtm.schedule_metrics", "spine.daily_cycle"),
        ),
        Loop(
            "lead_to_deal",
            "Lead to deal",
            "A lead arrives",
            "Signed and paid deposit, or lost with the reason recorded",
            ("gtm.schedule_sequences",),
        ),
        Loop(
            "order_to_delivery",
            "Order to delivery",
            "A deal is signed",
            "The customer accepts the work and the job's margin is known",
            ("gtm.deal.changed", "ops.watch_sla"),
        ),
        Loop(
            "invoice_to_cash",
            "Invoice to cash",
            "Work is delivered or a period ends",
            "Money is in the bank and matched to the invoice",
            ("ops.milestone.completed", "spine.daily_cycle"),
        ),
        Loop(
            "customer_to_renewal",
            "Customer to renewal",
            "A customer goes live",
            "They renew, expand or refer, or leave with the reason recorded",
            ("ops.watch_sla", "spine.daily_cycle"),
        ),
        Loop(
            "purchase_to_payment",
            "Purchase to payment",
            "The business needs to buy something",
            "Vendor paid on time, bill matched, cost assigned",
            ("spine.daily_cycle",),
        ),
        Loop(
            "record_to_report",
            "Record to report",
            "Any transaction happens",
            "Month closed, reports issued, a decision taken from them",
            ("spine.weekly_cycle",),
        ),
        Loop(
            "obligation_to_filing",
            "Obligation to filing",
            "A law creates a duty or a due date",
            "Filed on time, proof stored, zero penalty",
            ("spine.daily_cycle",),
        ),
        Loop(
            "hire_to_exit",
            "Hire to exit",
            "A role is needed",
            "Person hired, paid correctly every cycle, reviewed, and cleanly offboarded",
            ("people.employee.hired", "spine.daily_cycle"),
        ),
        Loop(
            "request_to_release",
            "Request to release",
            "A product or website change is wanted",
            "Shipped, working, and its effect on usage measured",
            ("ops.feedback.received", "product.feedback.linked"),
        ),
        Loop(
            "plan_to_learn",
            "Plan to learn",
            "A goal is set",
            "Forecast compared with the result and the plan updated",
            ("spine.brain.check_forecasts",),
        ),
        Loop(
            "need_to_deal",
            "Need to deal",
            "A business needs a supplier, partner or customer",
            "A deal with another business on the platform is signed and rated",
            ("network.village.deliver",),
        ),
    )
}

V1 = (("1.0.0", "First version: thin, but closed."),)

PACKS: dict[str, Pack] = {
    p.key: p
    for p in (
        Pack(
            "gtm.publisher",
            "gtm",
            "Content publishing",
            "stranger_to_lead",
            (
                "Draft from the brand book and the content calendar",
                "Check brand, facts and compliance in code",
                "Ask first for anything public and new in kind",
                "Publish through the official connection",
                "Verify the post is live on the platform",
                "Credit leads to the post through tracked links",
            ),
            ("linkedin", "x", "instagram", "youtube", "wordpress", "webflow"),
            (Proof("gtm.post.changed", (("status", "published"),)), Proof("gtm.contact.created")),
            "Audience growth; leads per piece; cost per piece",
            "1.0.0",
            V1,
            ("test_gtm_publishing.py::test_full_loop_in_practice_mode",),
            handshake="design",
        ),
        Pack(
            "gtm.nurture",
            "gtm",
            "Sequences and lead nurture",
            "lead_to_deal",
            (
                "Enrol leads that match a sequence's entry rule",
                "Send each step only with consent and inside quiet hours",
                "Stop on reply, unsubscribe or a deal",
                "Move the deal; record the loss reason when lost",
            ),
            ("smtp", "hubspot", "pipedrive", "zoho_crm"),
            (Proof("gtm.deal.changed", (("status", "won"),)), Proof("gtm.deal.changed", (("status", "lost"),))),
            "Win rate; days from lead to deal; loss reasons logged",
            "1.0.0",
            V1,
            ("test_gtm_crm.py::test_contact_scoring_reaches_mql_and_starts_nurture",),
        ),
        Pack(
            "ops.delivery",
            "ops",
            "Delivery projects",
            "order_to_delivery",
            (
                "Open a project when a deal is won",
                "Break it into milestones with dates",
                "Watch the dates; warn before they slip",
                "Close when the customer accepts; record the margin",
            ),
            ("notion", "asana", "trello", "jira", "slack"),
            (Proof("ops.project.completed"),),
            "Delivered on time and in full; rework rate; margin per job",
            "1.0.0",
            V1,
            ("test_ops.py::test_won_deal_starts_delivery_and_books_the_kickoff",),
            claims_from=("ops.project.started",),
        ),
        Pack(
            "finance.billing",
            "finance",
            "Quotes to invoices",
            "invoice_to_cash",
            (
                "Compute the invoice from the records in code",
                "Ask first before sending to a customer",
                "Send with a pay link to the business's own account",
                "Match the payment to the invoice",
            ),
            ("stripe", "razorpay", "zoho_books", "quickbooks", "xero"),
            (Proof("finance.invoice.paid"),),
            "Days to get paid; overdue amount; write-offs",
            "1.0.0",
            V1,
            ("test_finance.py::test_won_deal_is_invoiced_paid_and_booked_without_anyone_passing_notes",),
            handshake="accounting",
        ),
        Pack(
            "finance.collections",
            "finance",
            "Payment reminders",
            "invoice_to_cash",
            (
                "Find overdue invoices each day",
                "Remind politely on a schedule",
                "Escalate to a demand letter only with approval",
            ),
            ("smtp", "whatsapp"),
            (Proof("finance.invoice.paid"),),
            "Overdue amount; days to get paid",
            "1.0.0",
            V1,
            ("test_finance.py::test_overdue_invoices_are_chased_then_handed_to_legal",),
            handshake="legal",
        ),
        Pack(
            "ops.support",
            "ops",
            "Help desk",
            "customer_to_renewal",
            (
                "Triage each ticket",
                "Answer only from help articles; otherwise hand to a person",
                "Close when solved; feed requests to the roadmap",
            ),
            ("smtp", "whatsapp", "intercom", "zendesk", "freshdesk"),
            (Proof("ops.ticket.solved"), Proof("legal.contract.renewed")),
            "First-reply time; churn; revenue kept and grown",
            "1.0.0",
            V1,
            ("test_ops.py::test_tickets_are_answered_only_from_help_articles",),
            claims_from=("ops.ticket.created",),
        ),
        Pack(
            "finance.payables",
            "finance",
            "Bills and vendor payments",
            "purchase_to_payment",
            (
                "Record the bill and assign its cost",
                "Prepare the payment; a person approves",
                "Match the payment to the bill",
            ),
            ("zoho_books", "quickbooks", "xero", "razorpay"),
            (Proof("finance.bill.paid"),),
            "Vendors paid on time; unmatched items",
            "1.0.0",
            V1,
            ("test_finance.py::test_closed_tax_period_becomes_a_filing_task_and_then_a_payment",),
            handshake="accounting",
            claims_from=("finance.bill.created",),
        ),
        Pack(
            "finance.books",
            "finance",
            "Bookkeeping, bank matching and the month-end close",
            "record_to_report",
            (
                "Read the bank: a licensed feed, or the bank's own statement export",
                "Match what is certain in code; leave the rest as suggestions for a person",
                "Check the books agree with the bank's own balance",
                "Close the month as a decision; a closed month takes no more entries",
            ),
            ("bank statement import", "bank feeds"),
            (Proof("finance.month.closed"),),
            "Days to close the month; unmatched items",
            "1.0.0",
            V1,
            ("test_bank_and_close.py::test_a_month_is_matched_reconciled_closed_and_reopened",),
            handshake="accounting",
        ),
        Pack(
            "compliance.calendar",
            "compliance",
            "Compliance calendar: returns, payments, licences and year-end forms",
            "obligation_to_filing",
            (
                "Turn the country calendar, the business's own rules and its licences into dated items",
                "Make each a task for a person or a professional once it comes within its lead time",
                "Record the reference when it's done; a renewed licence gets its new expiry",
                "Past due and unfiled goes into the incident register",
            ),
            ("country calendars", "reminders", "the professional desk"),
            (Proof("compliance.item.filed"),),
            "Filings on time (target 100%); penalties (target zero)",
            "1.0.0",
            V1,
            ("test_compliance.py::test_the_calendar_makes_tasks_records_filings_and_misses",),
            handshake="tax",
            claims_from=("compliance.item.due",),
        ),
        Pack(
            "compliance.audit",
            "compliance",
            "Audit support",
            "record_to_report",
            (
                "Wait until the year's books are closed",
                "Collect journal, invoices, bills, bank lines, filings and approvals from the records",
                "Store the bundle and hand it over by a signed link when asked",
            ),
            ("audit bundle",),
            (Proof("compliance.audit_bundle.built"),),
            "Bundles ready when asked; questions answered from the records",
            "1.0.0",
            V1,
            ("test_compliance.py::test_an_audit_bundle_collects_the_records",),
            handshake="accounting",
        ),
        Pack(
            "strategy.review",
            "strategy",
            "Weekly review and reports",
            "record_to_report",
            (
                "Close the week from the ledger",
                "Issue the report with numbers computed in code",
                "Compare forecast with result",
                "Record the decision taken from it",
            ),
            (),
            (Proof("gtm.report.generated"), Proof("strategy.objective.changed")),
            "Days to close the month; forecast against actual",
            "1.0.0",
            V1,
            ("test_blueprint_gaps.py::test_the_coach_writes_the_week_from_the_records",),
            handshake="accounting",
        ),
        Pack(
            "finance.tax",
            "finance",
            "Sales tax returns",
            "obligation_to_filing",
            (
                "Compute the return from the books in code",
                "Hold for a licensed signature where the rules say so",
                "File only after approval; store the proof",
            ),
            ("zoho_books", "tally"),
            (Proof("finance.tax.filed"),),
            "Filings on time (target 100%); penalties (target zero)",
            "1.0.0",
            V1,
            (
                "test_finance.py::test_closed_tax_period_becomes_a_filing_task_and_then_a_payment",
                "test_desk_handshake.py::test_rules_send_big_or_unsure_actions_to_the_desk_by_themselves",
            ),
            handshake="tax",
            claims_from=("finance.tax.ready",),
        ),
        Pack(
            "people.payroll",
            "people",
            "Payroll run",
            "hire_to_exit",
            (
                "Compute pay and deductions in code",
                "A person approves the run",
                "Pay through Finance; issue payslips",
            ),
            ("razorpayx_payroll", "zoho_payroll", "gusto", "deel"),
            (Proof("people.payroll.paid"),),
            "Errors per run; paid on time (target 100%)",
            "1.0.0",
            V1,
            ("test_people.py::test_payroll_runs_through_people_and_finance_to_payslips",),
            handshake="payroll",
            claims_from=("people.payroll.computed",),
        ),
        Pack(
            "people.onboarding",
            "people",
            "Onboarding",
            "hire_to_exit",
            (
                "Start the checklist the day someone is hired",
                "Draft the agreement and NDA; set up their accounts",
                "Enrol required courses; open the probation review",
                "Tick what the records prove; people tick the rest",
            ),
            ("checklists", "contracts", "access tasks"),
            (Proof("people.checklist.completed", (("kind", "onboarding"),)),),
            "New hires still there at 90 days; days from hire to fully set up",
            "1.0.0",
            V1,
            ("test_people_hr.py::test_onboarding_and_offboarding_checklists_close_from_the_records",),
        ),
        Pack(
            "people.offboarding",
            "people",
            "Offboarding",
            "hire_to_exit",
            (
                "Start the checklist when a last day is set",
                "Remove every account; ask for a new owner of their subscriptions",
                "Final pay through payroll; devices back; handover written",
            ),
            ("checklists", "access tasks"),
            (Proof("people.checklist.completed", (("kind", "offboarding"),)),),
            "Accounts removed by the last day (target 100%)",
            "1.0.0",
            V1,
            ("test_people_hr.py::test_onboarding_and_offboarding_checklists_close_from_the_records",),
        ),
        Pack(
            "people.reviews",
            "people",
            "Performance reviews",
            "hire_to_exit",
            (
                "Open a probation review at 90 days and cycle reviews on the chosen months",
                "Collect the person's own notes, then the manager's with a rating and goals",
                "Remind when a review runs late",
            ),
            ("reviews",),
            (Proof("people.review.completed"),),
            "Reviews done on time",
            "1.0.0",
            V1,
            ("test_people_hr.py::test_reviews_need_the_managers_part_with_a_rating",),
        ),
        Pack(
            "people.learning",
            "people",
            "Learning and policies",
            "hire_to_exit",
            (
                "Enrol people in required courses for everyone or their team",
                "Ask everyone to acknowledge each policy version",
                "A new version asks again",
            ),
            ("courses", "policies"),
            (
                Proof("people.learning.completed"),
                Proof("people.policy.acknowledged"),
            ),
            "Required courses finished on time; policies acknowledged",
            "1.0.0",
            V1,
            ("test_people_hr.py::test_onboarding_and_offboarding_checklists_close_from_the_records",),
        ),
        Pack(
            "people.claims",
            "people",
            "Expense claims and reimbursements",
            "purchase_to_payment",
            (
                "Take the claim with its receipt",
                "A person approves; company-card spend is booked straight away",
                "Out-of-pocket becomes a bill to the person; payment asks first",
                "Mark the claim paid when the money goes out",
            ),
            ("payables",),
            (Proof("people.claim.paid"),),
            "Days from claim to paid; claims paid twice (target zero)",
            "1.0.0",
            V1,
            ("test_people_hr.py::test_claims_and_contractor_invoices_are_paid_through_payables",),
            claims_from=("people.claim.approved",),
        ),
        Pack(
            "people.contractors",
            "people",
            "Contractor payouts",
            "purchase_to_payment",
            (
                "Keep each contractor's rate",
                "Turn their invoice (amount or hours) into a bill once per reference",
                "Propose the payment; a person approves the money",
            ),
            ("payables", "deel"),
            (Proof("finance.bill.paid", (("category", "contractor"),)),),
            "Contractors paid on time; invoices paid twice (target zero)",
            "1.0.0",
            V1,
            ("test_people_hr.py::test_claims_and_contractor_invoices_are_paid_through_payables",),
            handshake="payroll",
            claims_from=("people.contractor.invoiced",),
        ),
        Pack(
            "finance.quotes",
            "finance",
            "Quotes",
            "lead_to_deal",
            (
                "Price the lines and send the quote with an accept link (a person approves the send)",
                "The customer accepts or declines on the link",
                "Accepting drafts the invoice from the same lines and proposes sending it",
                "Unanswered quotes expire",
            ),
            ("quotes", "invoices"),
            (Proof("finance.quote.accepted"),),
            "Quotes accepted; days from quote to answer",
            "1.0.0",
            V1,
            ("test_finance_more.py::test_a_quote_becomes_an_invoice_and_credits_settle_or_refund",),
            claims_from=("finance.quote.sent",),
        ),
        Pack(
            "finance.credits",
            "finance",
            "Credit notes and refunds",
            "invoice_to_cash",
            (
                "Take the amount and reason; never more than is left to credit",
                "A person approves the credit",
                "It settles the open balance first; the rest is refunded as a bill through payables",
            ),
            ("credit notes", "payables"),
            (Proof("finance.credit_note.issued"),),
            "Credits issued correctly; refunds paid on time",
            "1.0.0",
            V1,
            ("test_finance_more.py::test_a_quote_becomes_an_invoice_and_credits_settle_or_refund",),
        ),
        Pack(
            "finance.usage",
            "finance",
            "Usage billing",
            "invoice_to_cash",
            (
                "Record metered usage as it happens, once per key",
                "On the 1st, total each customer's usage for last month",
                "Take off included units and draft one invoice per meter and customer",
            ),
            ("meters", "invoices"),
            (Proof("finance.usage.billed"),),
            "Usage invoiced on the 1st (target 100%); billing disputes",
            "1.0.0",
            V1,
            ("test_finance_more.py::test_usage_is_billed_once_a_month",),
        ),
        Pack(
            "finance.forecast",
            "finance",
            "Cash forecast and budget",
            "plan_to_learn",
            (
                "Each Monday forecast 13 weeks of cash from open invoices, bills, payroll and usual spend",
                "Warn when cash may run out",
                "Four weeks later check the forecast against the cash that came",
                "Read the budget variance from the books",
            ),
            ("books", "budget"),
            (Proof("finance.forecast.checked"),),
            "Forecast error (lower is better)",
            "1.0.0",
            V1,
            ("test_finance_more.py::test_forecast_report_investor_update_and_data_room",),
            claims_from=("finance.forecast.made",),
        ),
        Pack(
            "finance.reports",
            "finance",
            "Management reports and data room",
            "record_to_report",
            (
                "When a month closes, compute P&L, balance sheet, runway, receivables by age and budget variance",
                "File the report in the data room",
                "Share folders by an expiring link and log every view",
            ),
            ("books", "data room"),
            (Proof("finance.report.made"),),
            "Reports ready the day the month closes",
            "1.0.0",
            V1,
            ("test_finance_more.py::test_forecast_report_investor_update_and_data_room",),
            handshake="accounting",
        ),
        Pack(
            "finance.investors",
            "finance",
            "Investor updates",
            "record_to_report",
            (
                "Draft the update from the closed month's numbers",
                "The founder adds what went well, what was hard and where investors can help",
                "Sending asks first",
            ),
            ("management report", "email"),
            (Proof("finance.investor_update.sent"),),
            "Updates sent every month",
            "1.0.0",
            V1,
            ("test_finance_more.py::test_forecast_report_investor_update_and_data_room",),
        ),
        Pack(
            "success.health",
            "ops",
            "Warnings when a customer may leave",
            "customer_to_renewal",
            (
                "Score customers daily: unpaid invoices, tickets, satisfaction, holds, failed payments, usage, silence",
                "Keep the reasons with the score",
                "Red opens a save task for a person; back to green counts as saved",
                "A cancelled subscription or lost renewal counts as churned",
            ),
            ("health score",),
            (Proof("success.customer.saved"),),
            "Churn (lower is better); customers at risk saved",
            "1.0.0",
            V1,
            ("test_success.py::test_health_falls_to_red_opens_a_save_task_and_recovery_counts_as_saved",),
            claims_from=("success.health.at_risk",),
        ),
        Pack(
            "success.renewals",
            "ops",
            "Renewals and upsell",
            "customer_to_renewal",
            (
                "Sixty days before a customer contract ends, prepare a renewal quote (sending asks first)",
                "Suggest an upsell when usage ran past what's included or the customer is healthy",
                "Accepting renews the contract for the same term; declining or lapsing is a lost renewal",
            ),
            ("quotes", "contracts"),
            (Proof("success.renewal.won"),),
            "Revenue kept and grown from existing customers",
            "1.0.0",
            V1,
            ("test_success.py::test_renewals_quote_and_renew_or_lose",),
            claims_from=("success.renewal.proposed",),
        ),
        Pack(
            "success.onboarding",
            "ops",
            "Customer onboarding",
            "order_to_delivery",
            (
                "A won deal starts the plan: welcome, kickoff, first result, 30-day check-in",
                "Kickoff and first result tick from the records",
                "People tick the rest",
            ),
            ("onboarding plan",),
            (Proof("success.onboarding.completed"),),
            "Days to first result; customers onboarded in full",
            "1.0.0",
            V1,
            ("test_success.py::test_customer_onboarding_starts_on_a_won_deal",),
        ),
        Pack(
            "success.knowledge",
            "ops",
            "Help-article gaps",
            "customer_to_renewal",
            (
                "Each week group questions answered by hand with no article behind them",
                "Topics asked three times or more become a write-this-article task",
                "A published article that covers the topic closes the gap",
            ),
            ("help articles",),
            (Proof("success.article_gap.closed"),),
            "Share of questions answered from articles",
            "1.0.0",
            V1,
            ("test_success.py::test_help_article_gaps_are_found_and_closed",),
            claims_from=("success.article_gap.found",),
        ),
        Pack(
            "ops.quality",
            "ops",
            "Quality checks",
            "order_to_delivery",
            (
                "Keep the business's checklist",
                "With the gate on, a milestone is delivered only after a check passes",
                "A failed check sends the work back and counts as rework",
            ),
            ("checklist",),
            (Proof("ops.quality.passed"),),
            "Rework rate (lower is better)",
            "1.0.0",
            V1,
            ("test_delivery.py::test_quality_gate_rework_time_and_the_jobs_margin",),
        ),
        Pack(
            "ops.capacity",
            "ops",
            "Time, capacity and margin per job",
            "order_to_delivery",
            (
                "Log time per person and project",
                "Capacity per week is each person's hours less approved leave; flag over-booking",
                "When a job finishes, work out its margin: revenue less time at cost and outside costs",
            ),
            ("timesheets", "capacity plan"),
            (Proof("ops.job.costed"),),
            "Margin per job; people over-booked (target zero)",
            "1.0.0",
            V1,
            (
                "test_delivery.py::test_quality_gate_rework_time_and_the_jobs_margin",
                "test_delivery.py::test_capacity_takes_off_leave_and_flags_overbooking",
            ),
        ),
        Pack(
            "ops.vendors",
            "ops",
            "Contractor and vendor coordination",
            "purchase_to_payment",
            (
                "Write the purchase order; sending it asks first (it commits money)",
                "Chase late orders once",
                "Delivered books the vendor's bill and proposes paying it",
            ),
            ("purchase orders", "payables"),
            (Proof("ops.po.delivered"),),
            "Orders delivered on time; bills matched to orders",
            "1.0.0",
            V1,
            ("test_delivery.py::test_purchase_orders_ask_first_become_bills_and_get_chased",),
            claims_from=("ops.po.sent",),
        ),
        Pack(
            "product.monitoring",
            "product",
            "Monitoring and uptime",
            "request_to_release",
            (
                "Fetch each watched address every few minutes through the public-only fetcher",
                "Two failures in a row: mark it down, open an incident, tell the founder",
                "The first success after that marks it up with the minutes it was down",
            ),
            ("uptime checks", "incidents"),
            (Proof("product.monitor.recovered"),),
            "Uptime (target 99.9%); minutes down",
            "1.0.0",
            V1,
            ("test_reliability.py::test_a_monitor_goes_down_opens_an_incident_and_recovers",),
            claims_from=("product.monitor.down",),
        ),
        Pack(
            "product.bugs",
            "product",
            "Bug fixing",
            "request_to_release",
            (
                "Give every open bug a severity and a fix-by date",
                "Flag bugs past their date",
                "Shipping a bug in a release records the days it took",
            ),
            ("roadmap", "releases"),
            (Proof("product.bug.fixed"),),
            "Defects open; days to fix by severity",
            "1.0.0",
            V1,
            ("test_reliability.py::test_bugs_get_a_fix_by_date_are_flagged_late_and_timed_when_shipped",),
            claims_from=("product.bug.overdue",),
        ),
        Pack(
            "product.analytics",
            "product",
            "Product analytics",
            "plan_to_learn",
            (
                "Take product events on a per-business key; hash user ids on arrival",
                "Compute active users, the business's funnel and fourth-week retention in code",
                "Keep a weekly snapshot",
            ),
            ("event ingest",),
            (Proof("product.analytics.snapshot"),),
            "Activation and retention trend",
            "1.0.0",
            V1,
            ("test_reliability.py::test_analytics_hash_users_and_compute_actives_funnel_and_retention",),
        ),
        Pack(
            "legal.contracts",
            "legal",
            "Templates, clause library and redlines",
            "obligation_to_filing",
            (
                "Draft from the business's templates, pulling in library clauses",
                "Keep every version; list the other side's changes line by line",
                "Check each library clause: kept, acceptable or flagged for a person",
                "Accepting a version makes it the text",
            ),
            ("templates", "clause library"),
            (Proof("legal.version.accepted"),),
            "Turnaround time; flagged clauses signed without review (target zero)",
            "1.0.0",
            V1,
            ("test_legal_drafting.py::test_clauses_and_a_redline_reviewed_clause_by_clause",),
            handshake="legal",
            claims_from=("legal.redline.reviewed",),
        ),
        Pack(
            "legal.esign",
            "legal",
            "E-signature",
            "obligation_to_filing",
            (
                "Fingerprint the text (SHA-256); sending for signature asks first",
                "Each signer reads, types their name and agrees on a signed link",
                "Keep name, time, address and fingerprint; everyone signed puts the contract in force",
            ),
            ("built-in signing", "docusign", "zoho_sign", "dropbox_sign"),
            (Proof("legal.signature.completed"),),
            "Days from sent to signed",
            "1.0.0",
            V1,
            ("test_legal_drafting.py::test_builtin_esignature_puts_the_contract_in_force",),
            claims_from=("legal.signature.sent",),
        ),
        Pack(
            "legal.ip",
            "legal",
            "Trademarks and IP",
            "obligation_to_filing",
            (
                "Keep the register of marks, patents, designs and domains",
                "Ninety days before a renewal, make a task for a person or the desk",
                "Record the new date when it's filed; past due marks lapse",
            ),
            ("IP register",),
            (Proof("legal.ip.renewed"),),
            "Renewals missed (target zero)",
            "1.0.0",
            V1,
            ("test_legal_drafting.py::test_ip_renewals_and_policies",),
            handshake="legal",
            claims_from=("legal.ip.renewal_due",),
        ),
        Pack(
            "legal.privacy",
            "legal",
            "Privacy and policies",
            "obligation_to_filing",
            (
                "Write the privacy policy, terms and cookie notice from the business's facts and connected tools",
                "Version and serve them at a public address",
                "Requests to see or erase data go through the data-request flow",
            ),
            ("policy writer", "data requests"),
            (Proof("legal.policy.published"),),
            "Policies current; data requests answered within 30 days",
            "1.0.0",
            V1,
            ("test_legal_drafting.py::test_ip_renewals_and_policies",),
        ),
        Pack(
            "admin.subscriptions",
            "legal",
            "Software subscriptions and unused seats",
            "purchase_to_payment",
            (
                "A month before a tool renews, compare paid seats with the people who use it",
                "Spare seats or an unused tool become a task with the saving",
                "Record the new seat count; the saving is kept",
            ),
            ("asset register", "access records"),
            (Proof("admin.seats.cut"),),
            "Spend on unused tools (target zero)",
            "1.0.0",
            V1,
            ("test_admin_packs.py::test_spare_seats_are_cut_before_renewal",),
            claims_from=("admin.seats.review",),
        ),
        Pack(
            "admin.procurement",
            "legal",
            "Procurement",
            "purchase_to_payment",
            (
                "Anyone can ask to buy something",
                "Above the threshold, two quotes; the cheapest is picked",
                "A person approves the spend; the bill goes through payables and the item onto the asset register",
            ),
            ("quotes", "payables", "asset register"),
            (Proof("admin.purchase.approved"),),
            "Purchases with quotes; days from ask to approved",
            "1.0.0",
            V1,
            ("test_admin_packs.py::test_purchases_need_quotes_and_become_bills_and_assets",),
        ),
        Pack(
            "admin.travel",
            "legal",
            "Travel",
            "purchase_to_payment",
            (
                "A trip is asked for with a budget; a person approves",
                "It goes on the calendar",
                "A week after it ends, travel claims for those dates are added up against the budget",
            ),
            ("calendar", "expense claims"),
            (Proof("admin.travel.closed"),),
            "Trips within budget",
            "1.0.0",
            V1,
            ("test_admin_packs.py::test_trips_close_against_travel_claims",),
            claims_from=("admin.travel.approved",),
        ),
        Pack(
            "admin.records",
            "legal",
            "Document filing and backups",
            "record_to_report",
            (
                "File each document by its words, once (fingerprint), with its retention",
                "Flag documents whose retention ran out",
                "Every week write a full copy of the data, read it back and check it; keep the last eight",
            ),
            ("document store", "backups"),
            (Proof("admin.backup.verified"),),
            "Backups verified weekly (target 100%); documents findable",
            "1.0.0",
            V1,
            ("test_admin_packs.py::test_documents_are_filed_once_and_backups_checked",),
            claims_from=("admin.backup.made",),
        ),
        Pack(
            "admin.tasks",
            "legal",
            "Access and devices",
            "hire_to_exit",
            (
                "Hiring opens a set-up task per standard account and device",
                "A last day opens a removal task for everything they hold",
                "A periodic review checks every account is still needed",
            ),
            ("access records", "google_workspace", "1password"),
            (Proof("admin.access.revoked"),),
            "Access removed on the last day (target 100%)",
            "1.0.0",
            V1,
            ("test_legal.py::test_hiring_and_leaving_open_and_close_every_door",),
            claims_from=("admin.access.granted",),
        ),
        Pack(
            "legal.tasks",
            "legal",
            "Contract signing task",
            "obligation_to_filing",
            (
                "A won deal or a hire drafts the agreement from the template",
                "A person sends it and marks it signed (or it's signed electronically)",
                "Its dates go on the calendar",
            ),
            ("templates", "calendar"),
            (Proof("legal.contract.signed"),),
            "Days from draft to signed",
            "1.0.0",
            V1,
            ("test_legal.py::test_won_deal_gets_an_agreement_signed_then_its_dates_remembered",),
            claims_from=("legal.contract.drafted",),
        ),
        Pack(
            "legal.collections",
            "legal",
            "Demand letters",
            "invoice_to_cash",
            (
                "Finance hands over invoices still unpaid after the reminders",
                "Draft a firm, polite demand letter",
                "A person approves sending it",
            ),
            ("templates", "email"),
            (Proof("finance.invoice.paid"),),
            "Escalated invoices collected",
            "1.0.0",
            V1,
            ("test_finance.py::test_overdue_invoices_are_chased_then_handed_to_legal",),
            handshake="legal",
        ),
        Pack(
            "people.leave",
            "people",
            "Leave",
            "hire_to_exit",
            (
                "Check the request against the allowance and team cover",
                "Within the rules it's approved; otherwise a person decides",
                "Approved leave goes on the calendar and into payroll",
            ),
            ("leave calendar",),
            (Proof("people.leave.approved"),),
            "Requests answered within a day",
            "1.0.0",
            V1,
            ("test_people.py::test_leave_is_checked_against_allowance_and_team_cover",),
        ),
        Pack(
            "gtm.ads",
            "gtm",
            "Ads",
            "stranger_to_lead",
            (
                "Starting ads always asks first",
                "Keep spend under the monthly ceiling",
                "Stop rules pause what doesn't work; budget changes follow results",
            ),
            ("google_ads", "meta_ads", "linkedin_ads"),
            (Proof("gtm.contact.created"),),
            "Cost per lead; spend within the cap",
            "1.0.0",
            V1,
            (
                "test_gtm_ads.py::test_starting_ads_always_asks_then_runs",
                "test_gtm_ads.py::test_lowering_the_cap_below_spend_pauses_everything",
            ),
        ),
        Pack(
            "gtm.brand",
            "gtm",
            "Brand book",
            "plan_to_learn",
            (
                "Draft the brand book from what the business says about itself",
                "The owner approves it",
                "Every post is checked against it",
            ),
            ("brand book",),
            (Proof("gtm.brand_book.approved"),),
            "Posts that pass the brand check",
            "1.0.0",
            V1,
            ("test_gtm_strategy.py::test_brand_book_draft_needs_owner_approval",),
        ),
        Pack(
            "gtm.campaigns",
            "gtm",
            "Campaigns",
            "stranger_to_lead",
            (
                "Recommend a campaign for the active goal",
                "Starting it asks first",
                "Plan the posts and measure against the goal",
            ),
            ("planner",),
            (Proof("gtm.campaign.changed", (("status", "active"),)),),
            "Goal progress per campaign",
            "1.0.0",
            V1,
            ("test_gtm_strategy.py::test_campaign_recommendation_start_and_planning",),
        ),
        Pack(
            "gtm.inbox",
            "gtm",
            "Inbox and replies",
            "stranger_to_lead",
            (
                "Sort incoming messages and comments",
                "Escalate what needs a person; draft the rest",
                "Public replies always ask first",
            ),
            ("inbox",),
            (Proof("gtm.message.sent"),),
            "Reply time; escalations handled",
            "1.0.0",
            V1,
            ("test_gtm_inbox_compliance.py::test_inbox_triage_escalates_and_drafts",),
        ),
        Pack(
            "gtm.landing",
            "gtm",
            "Landing pages and tracked links",
            "stranger_to_lead",
            (
                "Publish a landing page (asks first)",
                "Track links to it",
                "Credit each sign-up to the source that brought it",
            ),
            ("landing pages", "tracked links"),
            (Proof("gtm.contact.created"),),
            "Sign-up rate per page",
            "1.0.0",
            V1,
            ("test_gtm_growth.py::test_link_click_attributes_the_signup",),
        ),
        Pack(
            "gtm.newsletter",
            "gtm",
            "Newsletter",
            "lead_to_deal",
            (
                "Write the issue from recent content",
                "Send only to people who opted in",
                "One-click unsubscribe on every issue",
            ),
            ("email",),
            (Proof("gtm.newsletter.sent"),),
            "Open and click rates; unsubscribes",
            "1.0.0",
            V1,
            ("test_gtm_publishing.py::test_newsletter_goes_only_to_opted_in",),
        ),
        Pack(
            "network.handshake",
            "network",
            "Meetings between businesses",
            "need_to_deal",
            (
                "Agents of two businesses agree a time",
                "Each founder accepts",
                "Nothing beyond the meeting is shared",
            ),
            ("handshake",),
            (Proof("network.meeting.booked"),),
            "Meetings agreed without leaks",
            "1.0.0",
            V1,
            ("test_strategy_network.py::test_two_businesses_agree_a_meeting_and_nothing_else_leaks",),
        ),
        Pack(
            "spine.browser",
            "spine",
            "Browser fallback",
            "plan_to_learn",
            (
                "Where a tool has no API, run a written script in a browser",
                "Reading can run alone; submitting is a one-way door",
                "Every run is checked against what it expected and screenshotted",
            ),
            ("playwright",),
            (Proof("spine.browser.ran", (("status", "done"),)),),
            "Runs that met their check",
            "1.0.0",
            V1,
            ("test_browser_agent.py::test_submitting_is_a_one_way_door_and_a_missing_browser_says_so",),
        ),
        Pack(
            "spine.calendar",
            "spine",
            "Calendar invites",
            "lead_to_deal",
            (
                "Find a free time",
                "Draft the invite with the right people",
                "Sending the invite asks first",
            ),
            ("google_calendar", "outlook"),
            (Proof("spine.calendar.scheduled"),),
            "Meetings booked",
            "1.0.0",
            V1,
            ("test_assistant.py::test_people_resolve_from_contacts_and_invites_wait_for_approval",),
        ),
        Pack(
            "spine.apps",
            "spine",
            "Connected apps",
            "plan_to_learn",
            (
                "Read and search the apps the business connected, only where it allowed the AI to read",
                "Acting in an app (a message, a row, a file) always asks first: it can't be taken back",
                "Check the app's answer and record what was done",
            ),
            ("slack", "google_drive", "notion", "mcp"),
            (Proof("spine.app.used"),),
            "Work done in connected apps without a correction",
            "1.0.0",
            V1,
            ("test_powers_and_apps.py::test_writing_into_an_app_waits_for_approval",),
        ),
        Pack(
            "spine.map",
            "spine",
            "Your own map",
            "plan_to_learn",
            (
                "Keep what only this business works with, as it wrote it down: its own things, details and links",
                "Do the actions it added to them; one marked to ask waits for a yes, with what will change",
                "Ask before a change by the Project X team takes something out of sight or shows it to more people",
            ),
            (),
            (Proof("spine.map.record"), Proof("spine.map.published")),
            "Own actions done without being put back",
            "1.0.0",
            V1,
            ("test_map.py::test_an_action_that_needs_a_yes_waits_for_one",),
        ),
        Pack(
            "gtm.pr",
            "gtm",
            "Press list and pitching",
            "stranger_to_lead",
            (
                "Keep a press list with each journalist's beat",
                "Match each story to the beats it fits; one personal pitch each, at most monthly per journalist",
                "Log coverage with a tracking source and count the enquiries it brings",
            ),
            ("press list", "email"),
            (Proof("gtm.coverage.logged"),),
            "Coverage earned; enquiries from coverage",
            "1.0.0",
            V1,
            ("test_gtm_reputation.py::test_pitches_go_to_matching_beats_and_coverage_counts_enquiries",),
            claims_from=("gtm.pitch.sent",),
        ),
        Pack(
            "gtm.reviews",
            "gtm",
            "Reviews and ratings",
            "customer_to_renewal",
            (
                "Bring in reviews from the review sites, once each",
                "Draft a reply to every review (public, so it asks first); low scores tell the founder",
                "Ask happy customers for a review after a finished project, at most once a quarter",
            ),
            ("google_business", "trustpilot", "email"),
            (Proof("gtm.review.replied"),),
            "Review score (90 days); share of reviews answered",
            "1.0.0",
            V1,
            ("test_gtm_reputation.py::test_reviews_get_replies_and_happy_customers_are_asked_once",),
            claims_from=("gtm.review.asked",),
        ),
        Pack(
            "gtm.safety",
            "gtm",
            "Crisis watch and account safety",
            "plan_to_learn",
            (
                "Every hour compare unhappy reviews, tickets and mentions in the last day with the usual day",
                "A spike opens an incident and tells the founder",
                "Pause posting on every account until the founder says it's over; automated engagement never",
            ),
            ("reviews", "tickets", "inbox"),
            (Proof("gtm.crisis.resolved"),),
            "Hours from spike to the founder knowing",
            "1.0.0",
            V1,
            ("test_gtm_reputation.py::test_a_complaint_spike_opens_a_crisis_and_pauses_posting",),
            claims_from=("gtm.crisis.detected",),
        ),
        Pack(
            "gtm.speaking",
            "gtm",
            "Founder profile and speaking",
            "stranger_to_lead",
            (
                "Keep short and long founder bios from the business's own words",
                "Track talks and calls for papers; remind two weeks before each deadline",
                "Accepted talks go on the calendar",
            ),
            ("calendar",),
            (Proof("gtm.talk.accepted"),),
            "Talks given; enquiries after each",
            "1.0.0",
            V1,
            ("test_gtm_reputation.py::test_pitches_go_to_matching_beats_and_coverage_counts_enquiries",),
        ),
        Pack(
            "gtm.podcast",
            "gtm",
            "Podcast production",
            "stranger_to_lead",
            (
                "Plan the episode and guest",
                "From the transcript write show notes and chapters in code",
                "Publishing asks first and adds the episode to the business's podcast feed",
            ),
            ("rss feed",),
            (Proof("gtm.podcast.published"),),
            "Episodes published; listeners per episode",
            "1.0.0",
            V1,
            ("test_gtm_reputation.py::test_podcast_feed_and_event_signups",),
        ),
        Pack(
            "gtm.events",
            "gtm",
            "Events and webinars",
            "stranger_to_lead",
            (
                "Open a public sign-up with consent; each registration is a contact",
                "Remind everyone the day before",
                "Mark who came, move them forward in the funnel and send the recording to those who missed it",
            ),
            ("email", "calendar"),
            (Proof("gtm.event.attended"),),
            "Attendance rate; leads per event",
            "1.0.0",
            V1,
            ("test_gtm_reputation.py::test_podcast_feed_and_event_signups",),
            claims_from=("gtm.event.registered",),
        ),
        Pack(
            "gtm.visibility",
            "gtm",
            "Visibility in search and AI assistants",
            "stranger_to_lead",
            (
                "Check the site weekly: titles, descriptions, headings, words, alt text, contact details, name",
                "Serve a sitemap, crawler rules that welcome search and AI crawlers, llms.txt and Organization data",
                "Keep the score and the fix list",
            ),
            ("website", "google_search_console"),
            (Proof("gtm.visibility.audited"),),
            "Visibility score; searches for the business by name",
            "1.0.0",
            V1,
            ("test_gtm_reputation.py::test_visibility_audit_crawler_files_and_style_guide",),
        ),
        Pack(
            "gtm.style_guide",
            "gtm",
            "Name, identity and style guide",
            "plan_to_learn",
            (
                "Draft the brand book and have the owner approve it",
                "Turn the approved book into a style guide anyone can follow (voice, colours, do and don't)",
                "Every outgoing piece is checked against it",
            ),
            ("brand book",),
            (Proof("gtm.brand_book.approved"),),
            "Share of output passing the brand check",
            "1.0.0",
            V1,
            ("test_gtm_reputation.py::test_visibility_audit_crawler_files_and_style_guide",),
        ),
        Pack(
            "gtm.lead_research",
            "gtm",
            "Lead research",
            "stranger_to_lead",
            (
                "Gather what we already hold about the person and their company",
                "Read the company's homepage title and description, safely",
                "Score fit against the ideal customer, with reasons and a source for every fact",
            ),
            ("contacts", "web"),
            (Proof("gtm.lead.researched"),),
            "Fit of leads contacted; share that reply",
            "1.0.0",
            V1,
            ("test_gtm_sales.py::test_research_card_and_a_first_email_that_respects_opt_outs",),
        ),
        Pack(
            "gtm.outreach",
            "gtm",
            "Outbound first emails",
            "stranger_to_lead",
            (
                "Write a personal first email from the research card",
                "It asks first and carries one-click unsubscribe",
                "Never to anyone who opted out, bounced, was erased or got one in the last 90 days",
            ),
            ("email",),
            (Proof("spine.calendar.scheduled"),),
            "Replies and meetings per 100 first emails",
            "1.0.0",
            V1,
            ("test_gtm_sales.py::test_research_card_and_a_first_email_that_respects_opt_outs",),
            claims_from=("gtm.outreach.sent",),
        ),
        Pack(
            "gtm.meetings",
            "gtm",
            "Meeting prep and notes",
            "lead_to_deal",
            (
                "When a meeting with a contact is booked, and each morning for tomorrow's, put the brief together",
                "Who they are, research, open deals, unpaid invoices, open tickets, last notes",
                "Read the notes for action items: each becomes a reminder and the first sets the deal's next step",
            ),
            ("calendar", "pipeline"),
            (Proof("gtm.meeting.noted"),),
            "Meetings with a brief; deals with a next step after a meeting",
            "1.0.0",
            V1,
            ("test_gtm_sales.py::test_meeting_brief_and_notes_become_next_steps",),
            claims_from=("gtm.meeting.prepared",),
        ),
        Pack(
            "gtm.pipeline",
            "gtm",
            "Pipeline hygiene",
            "lead_to_deal",
            (
                "Check every open deal daily",
                "Flag deals stuck in a stage, without a next step, past their close date or without a value",
                "Keep each problem listed until it's fixed; tell the founder about new ones once",
            ),
            ("pipeline",),
            (Proof("gtm.pipeline.checked"),),
            "Open deals with no problems; days from lead to deal",
            "1.0.0",
            V1,
            ("test_gtm_sales.py::test_pipeline_hygiene_lists_problems_until_fixed",),
        ),
        Pack(
            "gtm.proposals",
            "gtm",
            "Proposals and pricing",
            "lead_to_deal",
            (
                "Price the lines from the price book or as given",
                "Discounts above the limit need the owner",
                "Write it on a quote so sending asks first; the price guide shows won values and win rate by band",
            ),
            ("quotes", "price book"),
            (Proof("finance.quote.accepted"),),
            "Win rate; loss reasons logged",
            "1.0.0",
            V1,
            ("test_gtm_sales.py::test_proposals_price_guide_and_scorecard",),
            claims_from=("gtm.proposal.created",),
        ),
        Pack(
            "gtm.partners",
            "gtm",
            "Partnerships",
            "need_to_deal",
            (
                "Each partner gets a code; contacts arriving with it are theirs",
                "When their deal is won, book the commission as a bill",
                "Its payment asks first",
            ),
            ("payables",),
            (Proof("finance.bill.paid", (("category", "commission"),)),),
            "Won deals from partners; commission per deal",
            "1.0.0",
            V1,
            ("test_gtm_sales.py::test_a_partner_referral_earns_a_commission_that_asks_to_be_paid",),
            claims_from=("gtm.partner.commission",),
        ),
        Pack(
            "strategy.pricing",
            "strategy",
            "Pricing",
            "plan_to_learn",
            (
                "Read win rates and loss reasons by price band from closed deals",
                "Test a new price on half the new proposals, by deal",
                "With enough closed deals per side, a winning price becomes a change that asks first",
            ),
            ("price book", "pipeline"),
            (Proof("strategy.price.changed"),),
            "Revenue per closed deal; win rate",
            "1.0.0",
            V1,
            (
                "test_strategy_steering.py::test_price_suggestion_waits_then_reads_closed_deals",
                "test_strategy_steering.py::test_a_price_test_splits_proposals_and_a_winner_becomes_a_change",
            ),
            claims_from=("strategy.price_test.decided",),
        ),
        Pack(
            "strategy.board",
            "strategy",
            "Board pack",
            "record_to_report",
            (
                "After each quarter: three numbers, forecast vs actual, months, objectives, risks, sales",
                "List the decisions waiting on the founder",
                "Send it to the board only after the founder says yes",
            ),
            ("books", "email"),
            (Proof("strategy.board_pack.sent"),),
            "Packs sent within three weeks of quarter end",
            "1.0.0",
            V1,
            ("test_strategy_steering.py::test_board_pack_is_built_once_and_sent_on_a_yes",),
            claims_from=("strategy.board_pack.built",),
        ),
        Pack(
            "network.referrals",
            "network",
            "Referrals and reputation",
            "need_to_deal",
            (
                "A verified member introduces two listed members it knows",
                "A yes opens a deal room from that one named option",
                "A paid deal converts it; reputation reads paid deals, ratings, disputes and introductions",
            ),
            ("village",),
            (Proof("network.referral.changed", (("status", "converted"),)),),
            "Introductions that become paid deals",
            "1.0.0",
            V1,
            ("test_village_referrals.py::test_an_introduction_leads_to_a_paid_deal_and_counts_for_the_referrer",),
        ),
        Pack(
            "gtm.learning",
            "gtm",
            "Weekly playbook update",
            "plan_to_learn",
            (
                "Each week read 90 days of a pack's decisions: wins, edits, rejections with reasons, undos, failures",
                "Keep a lesson only if the miss repeats in both halves of the window, in different weeks, 20%+ of it",
                "Put every changed playbook on one card; a yes ships it, a no is not asked again until history changes",
                "Undo restores the version before",
            ),
            ("memory", "decisions"),
            (Proof("spine.playbook.changed", (("status", "shipped"),)),),
            "Lessons shipped that cut the misses they came from",
            "1.0.0",
            V1,
            (
                "test_playbooks.py::test_a_lesson_needs_a_recurring_miss_in_both_halves_and_different_weeks",
                "test_playbooks.py::test_a_week_of_history_becomes_one_card_and_a_yes_ships_the_lessons",
                "test_playbooks.py::test_a_rejected_set_is_not_proposed_again_until_it_changes",
            ),
        ),
        Pack(
            "strategy.risks",
            "strategy",
            "Risk register",
            "plan_to_learn",
            (
                "Every week keep each risk the review finds: first seen, how likely, how bad, who owns it",
                "Close a risk when it stops being true; reopen it if it returns",
                "An accepted risk comes back on its review date",
            ),
            ("steering review", "risk register"),
            (Proof("strategy.risk.registered"),),
            "Open risks with an owner; risks closed against risks found",
            "1.0.0",
            V1,
            (
                "test_risk_register.py::test_found_risks_are_kept_closed_and_reopened",
                "test_risk_register.py::test_people_write_score_own_and_accept_risks",
            ),
            claims_from=("strategy.risk.raised",),
        ),
        Pack(
            "strategy.demand",
            "strategy",
            "Demand check and entry rule",
            "plan_to_learn",
            (
                "Collect sign-ups on a simple page and log real conversations",
                "Pass only when both targets are met by the deadline; fail when the deadline passes first",
                "The platform admits businesses that already earn or that passed",
            ),
            ("landing pages", "conversation log"),
            (Proof("strategy.demand.decided"),),
            "Checks that pass before anything is built",
            "1.0.0",
            V1,
            ("test_blueprint_gaps.py::test_a_demand_check_passes_on_signups_and_conversations",),
        ),
        Pack(
            "strategy.scenarios",
            "strategy",
            "Business model and scenarios",
            "plan_to_learn",
            (
                "Calibrate the driver model from what the departments report",
                "Turn a what-if question into settings, check them against allowed ranges, run the model",
                "Write the answer from the numbers in code",
            ),
            ("business model",),
            (Proof("strategy.simulation.asked"),),
            "Forecast against actual",
            "1.0.0",
            V1,
            ("test_simulation.py::test_ask_in_plain_words",),
        ),
        Pack(
            "people.hiring",
            "people",
            "Hiring",
            "hire_to_exit",
            (
                "Open the role with its must-haves; count each candidate's fit, never reject by score",
                "An offer always waits for the founder and goes out labelled as from an AI",
                "A person makes the hire; onboarding starts by itself",
            ),
            ("openings", "candidates", "email"),
            (Proof("people.candidate.moved", (("stage", "hired"),)),),
            "Days to hire; new hires still there at 90 days",
            "1.0.0",
            V1,
            (
                "test_hiring.py::test_a_search_from_opening_to_a_hire",
                "test_hiring.py::test_old_rejections_are_erased_and_waiting_candidates_nudged",
            ),
            handshake="hr",
            claims_from=("people.opening.changed",),
        ),
        Pack(
            "gtm.experiments",
            "gtm",
            "Experiments",
            "plan_to_learn",
            (
                "Split an audience between two versions",
                "Declare a winner only with enough evidence",
                "Feed the result into the weekly playbook update",
            ),
            ("experiments",),
            (Proof("gtm.experiment.changed"),),
            "Experiments that reach a clear result",
            "1.0.0",
            V1,
            ("test_gtm_growth.py::test_experiment_view_declares_winner_only_with_enough_evidence",),
        ),
        Pack(
            "product.website",
            "product",
            "Website build and release",
            "request_to_release",
            (
                "Build from the free theme, or the advanced or human way",
                "Publish only after approval",
                "Check the page is live; measure its effect",
            ),
            ("github", "vercel", "netlify"),
            (Proof("product.release.published"), Proof("product.site.changed", (("status", "published"),))),
            "Uptime; days from request to release; defects",
            "1.0.0",
            V1,
            ("test_ways_and_websites.py::test_the_free_website_from_draft_to_live_through_approval",),
            handshake="web",
        ),
        Pack(
            "gtm.goals",
            "gtm",
            "Goals and the plan",
            "plan_to_learn",
            (
                "Set the goal with a forecast and a confidence",
                "Pace it every day",
                "Check the forecast when it falls due",
                "Fix the driver that was wrong",
            ),
            (),
            (Proof("spine.forecast.checked"), Proof("gtm.goal.paced")),
            "Forecast against actual; the three numbers",
            "1.0.0",
            V1,
            ("test_blueprint_gaps.py::test_forecasts_are_registered_when_actions_run_and_checked_when_due",),
        ),
        Pack(
            "network.village",
            "network",
            "Village deals",
            "need_to_deal",
            (
                "Shortlist at least three comparable members, in random order",
                "Talk in the deal room; offers as forms inside the mandate",
                "Both founders sign",
                "Confirm payment; rate",
            ),
            (),
            (Proof("network.village.deal", (("step", "signed"),)), Proof("network.village.deal", (("step", "rated"),))),
            "Deals closed between members; value per member",
            "1.0.0",
            V1,
            ("test_village.py::test_a_deal_from_shortlist_to_two_signatures_payment_rating_and_a_mediated_dispute",),
        ),
    )
}


def stage_of(levels: list[int]) -> str:
    """Draft (suggests only), Supervised (acts after approval), Trusted (acts and reports)."""
    if not levels:
        return "supervised"
    lowest = min(levels)
    if lowest <= int(Level.DRAFT):
        return "draft"
    return "supervised" if lowest == int(Level.ASK_FIRST) else "trusted"


async def _count_events(session: AsyncSession, business_id: uuid.UUID, proof: Proof, since: datetime) -> int:
    stmt = (
        select(func.count())
        .select_from(LedgerEvent)
        .where(
            LedgerEvent.business_id == business_id, LedgerEvent.type == proof.event, LedgerEvent.occurred_at >= since
        )
    )
    for key, value in proof.where:
        stmt = stmt.where(LedgerEvent.data[key].astext == value)
    return int(await session.scalar(stmt) or 0)


async def verify(session: AsyncSession, business_id: uuid.UUID, pack: Pack, since: datetime) -> dict[str, Any]:
    """Claimed (what the agents say they did) against proven (outcomes in the ledger). The gap is "marked done"
    that isn't done."""
    keys = [a.key for a in pack.actions()]
    claimed = 0
    if keys:
        claimed += int(
            await session.scalar(
                select(func.count())
                .select_from(LedgerEvent)
                .where(
                    LedgerEvent.business_id == business_id,
                    LedgerEvent.type == "spine.action.executed",
                    LedgerEvent.occurred_at >= since,
                    LedgerEvent.data["action_type"].astext.in_(keys),
                )
            )
            or 0
        )
    for event in pack.claims_from:
        claimed += await _count_events(session, business_id, Proof(event), since)
    proofs = {
        (p.event + "".join(f"[{k}={v}]" for k, v in p.where)): await _count_events(session, business_id, p, since)
        for p in pack.proofs
    }
    proven = sum(proofs.values())
    return {
        "claimed": claimed,
        "proven": proven,
        "by_proof": proofs,
        "unproven": max(0, claimed - proven),
        "rule": "Proof is read from the ledger, never from what an agent says it did.",
    }


async def _learned(session: AsyncSession, business_id: uuid.UUID, pack: Pack, since: datetime) -> int:
    keys = [a.key for a in pack.actions()]
    moved = 0
    if keys:
        moved += int(
            await session.scalar(
                select(func.count())
                .select_from(AutonomyState)
                .where(
                    AutonomyState.business_id == business_id,
                    AutonomyState.action_type.in_(keys),
                    (AutonomyState.total_runs + AutonomyState.total_rejections + AutonomyState.total_reversals) > 0,
                )
            )
            or 0
        )
        moved += int(
            await session.scalar(
                select(func.count())
                .select_from(MemoryCase)
                .where(
                    MemoryCase.business_id == business_id,
                    MemoryCase.action_type.in_(keys),
                    MemoryCase.created_at >= since,
                )
            )
            or 0
        )
    if pack.loop == "plan_to_learn":  # its learning is the forecast check itself
        moved += await _count_events(session, business_id, Proof("spine.forecast.checked"), since)
    return moved


def trigger_registered(name: str) -> bool:
    """A schedule, a job, or an event that some department actually reacts to (a bus subscriber)."""
    from projectx.spine.bus import subscribers
    from projectx.spine.jobs.registry import get_job, periodic_specs

    return get_job(name) is not None or any(p.name == name for p in periodic_specs()) or bool(subscribers(name))


async def pack_view(session: AsyncSession, business_id: uuid.UUID, pack: Pack, since: datetime) -> dict[str, Any]:
    from projectx.spine.policy.autonomy import get_state
    from projectx.spine.sops import in_force

    levels = {}
    for a in pack.actions():
        state = await get_state(session, business_id, a)
        levels[a.key] = Level(state.level).slug
    return {
        "key": pack.key,
        "module": pack.module,
        "title": pack.title,
        "loop": pack.loop,
        "stage": stage_of([int(Level.from_slug(v)) for v in levels.values()]),
        "parts": {
            "playbook": (steps := await in_force(session, pack.key))["steps"],
            "playbook_by": steps["by"],
            "tools": list(pack.tools),
            "policy": levels,
            "verifier": await verify(session, business_id, pack, since),
            "memory": {
                "recent_cases": int(
                    await session.scalar(
                        select(func.count())
                        .select_from(MemoryCase)
                        .where(
                            MemoryCase.business_id == business_id,
                            MemoryCase.action_type.in_([a.key for a in pack.actions()] or [""]),
                        )
                    )
                    or 0
                )
            },
            "handshake": pack.handshake,
            "version": {
                "number": pack.version,
                "changelog": [list(c) for c in pack.changelog],
                "tests": list(pack.tests),
            },
        },
        "graded_by": pack.graded_by,
    }


async def loop_status(
    session: AsyncSession, business_id: uuid.UUID, now: datetime, days: int = 30
) -> list[dict[str, Any]]:
    since = now - timedelta(days=days)
    out = []
    for loop in LOOPS.values():
        packs = [p for p in PACKS.values() if p.loop == loop.key]
        triggered = any(trigger_registered(t) for t in loop.triggers)
        verified = [await verify(session, business_id, p, since) for p in packs]
        recorded = sum(v["proven"] for v in verified)
        learned = sum([await _learned(session, business_id, p, since) for p in packs])
        checks = {
            "starts_by_itself": triggered,
            "measured_outcome": bool(packs),
            "in_the_record": recorded > 0,
            "changes_next_run": learned > 0,
        }
        out.append(
            {
                "key": loop.key,
                "title": loop.title,
                "starts_when": loop.starts_when,
                "closed_when": loop.closed_when,
                "packs": [p.key for p in packs],
                "checks": checks,
                "closed": all(checks.values()),
                "outcomes_30d": recorded,
                "unproven_30d": sum(v["unproven"] for v in verified),
            }
        )
    return out


async def ship_versions(session: AsyncSession, business_id: uuid.UUID) -> list[str]:
    """A new pack version drops its actions one level (never below Ask first) until it earns them back."""
    from projectx.spine.policy.autonomy import demote_pack
    from projectx.spine.sops import versions

    written, changed = await versions(session), []
    for pack in PACKS.values():
        version = f"{pack.version}{written.get(pack.key, '')}"
        changed += await demote_pack(session, business_id, pack.key, version=version)
    return changed


async def ship_version(session: AsyncSession, business_id: uuid.UUID, key: str) -> list[str]:
    """The same for one pack, at once, when a business changes its own steps."""
    from projectx.spine.policy.autonomy import demote_pack
    from projectx.spine.sops import versions

    written = (await versions(session)).get(key, "")
    return await demote_pack(session, business_id, key, version=f"{PACKS[key].version}{written}")
