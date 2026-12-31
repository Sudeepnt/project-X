"""The business ontology (founder's mandate, step D): every object the business is made of, as one graph.

Agents and people read and write the same objects; nothing important lives only in chat or email. Each object type
carries four things:

- **properties**: read from its table's columns (money, dates, status and links are marked);
- **links**: foreign keys, plus the `*_id` columns that have none, declared here (`DECLARED`);
- **actions**: every registered action acts on exactly one kind (`ACTION_KIND`);
- **owner and rules**: per business, from the packs that work on the kind (`PACK_KINDS`): who does it, its written
  steps, its gate, and the specialist who owns the department (`view.owner_and_rules`).

The cash loop is one path through the graph: Client → Deal → Proposal → Contract → Project → Invoice → Payment
(`cash_loop.PATH`), and every object on it links to the eight the mandate names: Person, Vendor, Employee, Expense,
Document, Task, Decision, Rule. Every pack must map to existing kinds before an agent is built for it: the tests check
that every registered action and pack is mapped, and that every action of a pack acts on one of the pack's kinds.

Decided by default (written in docs/HANDOFF.md):
- A client and a person are the same row of `contacts`. "Client" is the contact as a buyer: what the cash loop links
  (deals, contracts, projects, invoices, payments, quotes, subscriptions, customer success). "Person" is the contact as
  a human: leads, the people at a client, who gets messages, meetings, tickets and outreach.
- An expense is money the business spends: a bill (`fin_bills`) or a team member's claim (`people_expense_claims`).
- A rule is a rule the business has written down: its gate rule per pack (activation `pack_rules`, whose id is the pack
  key), who is asked first (`help_rules`), and its compliance calendar (`compliance_rules`).
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from functools import cache
from typing import Any

from sqlalchemy import Column, Date, DateTime, Table
from sqlalchemy.orm import DeclarativeBase

from projectx.spine.twin.cash_loop import PATH as CASH_LOOP


@dataclass(frozen=True)
class ObjectType:
    kind: str
    title: str
    department: str
    models: tuple[str, ...]  # "module:Class"; the first holds most of them
    what: str
    on_cash_loop: bool = False


def _t(kind: str, title: str, department: str, models: str, what: str) -> ObjectType:
    return ObjectType(kind, title, department, tuple(models.split()), what, kind in CASH_LOOP)


TWIN = "projectx.spine.twin.models"
FIN = "projectx.modules.finance"
OPS = "projectx.modules.ops"
LEGAL = "projectx.modules.legal"
PEOPLE = "projectx.modules.people"
GTM = "projectx.modules.gtm"
STRAT = "projectx.modules.strategy"
PROD = "projectx.modules.product"
NET = "projectx.modules.network"

TYPES: tuple[ObjectType, ...] = (
    # The cash loop, in order.
    _t("client", "Client", "gtm", f"{TWIN}:Contact", "Someone who buys from the business."),
    _t("deal", "Deal", "gtm", f"{TWIN}:Deal", "A sale in progress, won or lost."),
    _t("proposal", "Proposal", "gtm", f"{GTM}.sales:SalesProposal", "What the business offers to do, and its price."),
    _t("contract", "Contract", "legal", f"{LEGAL}.models:Contract", "An agreement, with dates and notice."),
    _t("project", "Project", "ops", f"{OPS}.models:Project", "Work being delivered for a client."),
    _t("invoice", "Invoice", "finance", f"{FIN}.models:Invoice", "Money a client owes."),
    _t("payment", "Payment", "finance", f"{TWIN}:Payment", "Money received."),
    # What every object on the cash loop links to.
    _t("person", "Person", "gtm", f"{TWIN}:Contact", "A person the business knows: a lead, or someone at a client."),
    _t("vendor", "Vendor", "ops", f"{OPS}.delivery:Vendor", "A supplier or contractor firm the business buys from."),
    _t("employee", "Employee", "people", f"{PEOPLE}.models:Employee", "A person on the team."),
    _t(
        "expense",
        "Expense",
        "finance",
        f"{FIN}.models:Bill {PEOPLE}.hr:ExpenseClaim",
        "Money the business spends: a bill, or a team member's claim.",
    ),
    _t("document", "Document", "legal", f"{LEGAL}.admin:Document", "A filed document."),
    _t("task", "Task", "ops", f"{OPS}.models:Task", "A step of a project, some of them billable milestones."),
    _t(
        "decision",
        "Decision",
        "spine",
        "projectx.spine.decisions.models:Decision",
        "Something waiting for, or given, a yes or no.",
    ),
    _t(
        "rule",
        "Rule",
        "spine",
        "projectx.spine.activation.models:PackRule projectx.spine.bench.models:HelpRule "
        "projectx.modules.compliance.service:ComplianceRule",
        "A rule the business has written down: a pack's gate, who is asked first, a compliance date rule.",
    ),
    # Finance.
    _t("quote", "Quote", "finance", f"{FIN}.selling:Quote", "A priced offer the client can accept online."),
    _t("credit_note", "Credit note", "finance", f"{FIN}.selling:CreditNote", "Money given back against an invoice."),
    _t(
        "subscription",
        "Subscription",
        "finance",
        f"{FIN}.payments:CustomerSubscription",
        "A client who pays every period.",
    ),
    _t("usage_meter", "Usage meter", "finance", f"{FIN}.selling:UsageMeter", "Something billed by how much is used."),
    _t("tax_filing", "Tax filing", "finance", f"{FIN}.models:TaxFiling", "A tax return that falls due."),
    _t(
        "month_close", "Month close", "finance", f"{FIN}.bank:MonthClose", "The books of one month, checked and locked."
    ),
    _t(
        "bank_transaction",
        "Bank transaction",
        "finance",
        f"{FIN}.bank:BankTransaction",
        "A line on the bank statement.",
    ),
    _t("journal_entry", "Journal entry", "finance", f"{FIN}.models:JournalEntry", "One balanced entry in the books."),
    _t("cash_forecast", "Cash forecast", "finance", f"{FIN}.planning:CashForecast", "Cash in and out, weeks ahead."),
    _t(
        "management_report",
        "Management report",
        "finance",
        f"{FIN}.planning:ManagementReport",
        "The month's numbers, explained.",
    ),
    _t(
        "data_room_document",
        "Data room document",
        "finance",
        f"{FIN}.planning:RoomDocument",
        "A document shared with investors.",
    ),
    _t("investor_update", "Investor update", "finance", f"{FIN}.planning:InvestorUpdate", "A letter to investors."),
    # Operations and customer success.
    _t("ticket", "Ticket", "ops", f"{OPS}.models:Ticket", "Someone asking for help."),
    _t("article", "Help article", "ops", f"{OPS}.models:Article", "An answer written once, used for every ticket."),
    _t("purchase_order", "Purchase order", "ops", f"{OPS}.delivery:PurchaseOrder", "Work ordered from a vendor."),
    _t("time_entry", "Time entry", "ops", f"{OPS}.delivery:TimeEntry", "Time spent on a project."),
    _t("quality_check", "Quality check", "ops", f"{OPS}.delivery:QualityCheck", "A delivered milestone, checked."),
    _t("job_margin", "Job margin", "ops", f"{OPS}.delivery:JobMargin", "What a finished project earned."),
    _t("customer_health", "Customer health", "ops", f"{OPS}.success:CustomerHealth", "How likely a client is to stay."),
    _t("renewal", "Renewal", "ops", f"{OPS}.success:Renewal", "A contract coming up for renewal."),
    _t(
        "customer_onboarding",
        "Customer onboarding",
        "ops",
        f"{OPS}.success:CustomerOnboarding",
        "A new client's first steps.",
    ),
    _t("article_gap", "Article gap", "ops", f"{OPS}.success:ArticleGap", "A question no help article answers yet."),
    # Legal and admin.
    _t("obligation", "Obligation", "legal", f"{LEGAL}.models:Obligation", "Something a contract makes someone do."),
    _t("clause", "Clause", "legal", f"{LEGAL}.drafting:Clause", "A clause from the business's library."),
    _t(
        "signature_request",
        "Signature request",
        "legal",
        f"{LEGAL}.drafting:SignatureRequest",
        "A contract out for signature.",
    ),
    _t(
        "ip_asset", "Trademark or IP", "legal", f"{LEGAL}.drafting:IpAsset", "A trademark, domain or other IP to renew."
    ),
    _t("policy_doc", "Policy", "legal", f"{LEGAL}.drafting:PolicyDoc", "A privacy or other public policy."),
    _t(
        "data_request",
        "Data request",
        "legal",
        f"{GTM}.models.compliance:DataRequest",
        "Someone asking for, or to erase, their data.",
    ),
    _t("asset", "Asset", "legal", f"{LEGAL}.models:Asset", "A device or software subscription the business owns."),
    _t("seat_review", "Seat review", "legal", f"{LEGAL}.admin:SeatReview", "Unused seats on a software subscription."),
    _t(
        "purchase_request",
        "Purchase request",
        "legal",
        f"{LEGAL}.admin:PurchaseRequest",
        "Someone asking to buy something.",
    ),
    _t("trip", "Trip", "legal", f"{LEGAL}.admin:Trip", "Travel to approve and book."),
    _t("access", "Access", "legal", f"{LEGAL}.models:Access", "Someone's access to a tool, given or taken away."),
    _t("backup", "Backup", "legal", f"{LEGAL}.admin:Backup", "A copy of the business's records."),
    # Compliance.
    _t(
        "compliance_item",
        "Compliance item",
        "compliance",
        "projectx.modules.compliance.service:ComplianceItem",
        "A filing, payment or renewal.",
    ),
    _t(
        "licence",
        "Licence",
        "compliance",
        "projectx.modules.compliance.service:Licence",
        "A licence with a renewal date.",
    ),
    _t(
        "audit_bundle",
        "Audit bundle",
        "compliance",
        "projectx.modules.compliance.service:AuditBundle",
        "Records gathered for an auditor.",
    ),
    # People.
    _t("payroll_run", "Payroll run", "people", f"{PEOPLE}.models:PayrollRun", "One month's pay for the team."),
    _t("leave_request", "Leave request", "people", f"{PEOPLE}.models:LeaveRequest", "Time off, asked for."),
    _t("opening", "Opening", "people", f"{PEOPLE}.hiring:Opening", "A role the business is hiring for."),
    _t("candidate", "Candidate", "people", f"{PEOPLE}.hiring:Candidate", "Someone applying for an opening."),
    _t("contractor", "Contractor", "people", f"{PEOPLE}.hr:Contractor", "A freelancer the business pays."),
    _t("checklist", "Checklist", "people", f"{PEOPLE}.hr:Checklist", "Joining or leaving steps for one person."),
    _t(
        "performance_review",
        "Performance review",
        "people",
        f"{PEOPLE}.hr:PerformanceReview",
        "A review of someone's work.",
    ),
    _t("course", "Course", "people", f"{PEOPLE}.hr:Course", "Something the team learns."),
    _t("hr_policy", "Team policy", "people", f"{PEOPLE}.hr:Policy", "A policy the team reads and accepts."),
    # Growth and sales.
    _t(
        "content",
        "Content",
        "gtm",
        f"{GTM}.models.content:ContentItem {GTM}.models.content:ContentVariant",
        "A piece of content and its versions per channel.",
    ),
    _t("post", "Post", "gtm", f"{GTM}.models.channels:Post", "Content published on a channel."),
    _t("campaign", "Campaign", "gtm", f"{GTM}.models.strategy:Campaign", "A planned push toward a goal."),
    _t("promo_code", "Promo code", "gtm", f"{GTM}.models.growth:PromoCode", "A limited-time offer."),
    _t("ad_campaign", "Ad campaign", "gtm", f"{GTM}.models.ads:AdCampaign", "Paid ads on one platform."),
    _t(
        "channel_account",
        "Channel account",
        "gtm",
        f"{GTM}.models.channels:ChannelAccount",
        "The business's account on a platform.",
    ),
    _t("crisis", "Crisis", "gtm", f"{GTM}.reputation:Crisis", "Something public going wrong."),
    _t("message", "Message", "gtm", f"{GTM}.models.nurture:Message", "An email or message sent to one person."),
    _t("sequence", "Sequence", "gtm", f"{GTM}.models.nurture:Sequence", "Messages sent in order to nurture leads."),
    _t(
        "newsletter", "Newsletter issue", "gtm", f"{GTM}.models.nurture:NewsletterIssue", "One issue of the newsletter."
    ),
    _t("review", "Review", "gtm", f"{GTM}.reputation:Review", "A public rating of the business."),
    _t("inbox_item", "Inbox item", "gtm", f"{GTM}.models.engagement:InboxItem", "A comment or message to answer."),
    _t(
        "landing_page",
        "Landing page",
        "gtm",
        f"{GTM}.models.growth:LandingPage",
        "A page made to turn visits into leads.",
    ),
    _t(
        "tracked_link",
        "Tracked link",
        "gtm",
        f"{GTM}.models.growth:TrackedLink",
        "A link that credits leads to its source.",
    ),
    _t("episode", "Podcast episode", "gtm", f"{GTM}.media:Episode", "One episode of the podcast."),
    _t("marketing_event", "Event", "gtm", f"{GTM}.media:MarketingEvent", "An event or webinar the business runs."),
    _t("talk", "Talk", "gtm", f"{GTM}.reputation:Talk", "A talk or appearance by the founder."),
    _t("pitch", "Press pitch", "gtm", f"{GTM}.reputation:Pitch", "A story offered to a journalist."),
    _t(
        "visibility_audit",
        "Visibility check",
        "gtm",
        f"{GTM}.media:VisibilityAudit",
        "How the business shows up in search and AI answers.",
    ),
    _t("goal", "Goal", "gtm", f"{GTM}.models.strategy:Goal", "A number the business is working toward."),
    _t("brand_book", "Brand book", "gtm", f"{GTM}.models.brand:BrandBook", "How the business looks and sounds."),
    _t("experiment", "Experiment", "gtm", f"{GTM}.models.learning:Experiment", "Two or more versions, measured."),
    _t(
        "playbook",
        "Playbook",
        "gtm",
        "projectx.spine.playbooks:PlaybookVersion",
        "What has worked, written down weekly.",
    ),
    _t("outreach", "Outreach", "gtm", f"{GTM}.sales:Outreach", "A first email to a prospect."),
    _t("lead_research", "Lead research", "gtm", f"{GTM}.sales:LeadResearch", "What is known about a prospect."),
    _t("meeting_prep", "Meeting brief", "gtm", f"{GTM}.sales:MeetingPrep", "A brief before a sales meeting."),
    _t("meeting_note", "Meeting notes", "gtm", f"{GTM}.sales:MeetingNote", "What was said and agreed in a meeting."),
    _t(
        "hygiene_issue",
        "Pipeline issue",
        "gtm",
        f"{GTM}.sales:HygieneIssue",
        "A deal that is stale or missing something.",
    ),
    _t("partner", "Partner", "gtm", f"{GTM}.sales:Partner", "A partner who refers or resells."),
    # Calendar.
    _t("meeting", "Meeting", "spine", "projectx.spine.calendar.models:CalendarEvent", "A meeting on the calendar."),
    _t("reminder", "Reminder", "spine", "projectx.spine.calendar.models:Reminder", "Something to remember by a date."),
    _t(
        "app_connection",
        "Connected app",
        "spine",
        "projectx.spine.apps.models:AppConnection",
        "An outside tool the business connected, and what agents may do in it.",
    ),
    _t(
        "browser_run",
        "Browser run",
        "spine",
        "projectx.spine.browser.models:BrowserRun",
        "Work done on a website that has no API.",
    ),
    _t(
        "map",
        "Map version",
        "spine",
        "projectx.spine.map.models:MapVersion",
        "The business's own part of the map, as it was published: its own things, details, links and actions.",
    ),
    # Strategy.
    _t("objective", "Objective", "strategy", f"{STRAT}.models:Objective", "What the business wants this quarter."),
    _t(
        "strategy_review",
        "Weekly review",
        "strategy",
        f"{STRAT}.models:Review",
        "The week's numbers and what to change.",
    ),
    _t("board_pack", "Board pack", "strategy", f"{STRAT}.steering:BoardPack", "Papers for a board meeting."),
    _t(
        "price_test",
        "Price test",
        "strategy",
        f"{STRAT}.steering:PriceTest",
        "Prices tried side by side, and the winner.",
    ),
    _t("risk", "Risk", "strategy", f"{STRAT}.models:RiskEntry", "Something that could hurt the business."),
    _t(
        "demand_check",
        "Demand check",
        "strategy",
        f"{STRAT}.models:DemandCheck",
        "Whether people want it, before it's built.",
    ),
    _t("simulation", "Simulation", "strategy", f"{STRAT}.models:SimulationRun", "The business played forward."),
    # Product.
    _t("product_item", "Product item", "product", f"{PROD}.models:Item", "A feature request or bug."),
    _t("monitor", "Monitor", "product", f"{PROD}.reliability:Monitor", "A check that the product is up."),
    _t("release", "Release", "product", f"{PROD}.models:Release", "A version shipped."),
    _t(
        "analytics_snapshot",
        "Product analytics",
        "product",
        f"{PROD}.reliability:AnalyticsSnapshot",
        "How the product is used.",
    ),
    _t("site", "Website", "product", f"{PROD}.models:Site", "The business's website."),
    # The network.
    _t(
        "village_deal",
        "Village deal",
        "network",
        f"{NET}.village_models:VillageDeal",
        "A deal with another business on the platform.",
    ),
    _t(
        "agent_message",
        "Agent message",
        "network",
        f"{NET}.a2a:A2ATask {NET}.a2a:A2AOutbound",
        "Work asked of, or by, another business's agent.",
    ),
    _t(
        "handshake_meeting",
        "Meeting between businesses",
        "network",
        f"{NET}.models:HandshakeMeeting",
        "A meeting asked for by another business.",
    ),
    _t("referral", "Referral", "network", f"{NET}.referrals:VillageReferral", "One business introducing another."),
)

BY_KIND: dict[str, ObjectType] = {t.kind: t for t in TYPES}

# The kinds the older map (`graph.ENTITIES`, `deadlines()`) uses, so its references open here too.
ALIASES: dict[str, str] = {"contact": "person", "bill": "expense", "event": "meeting"}

# One table, two kinds: a link into `contacts` is a client on the cash loop and money side, a person elsewhere.
PRIMARY_KIND: dict[str, str] = {"contacts": "person"}
CLIENT_SIDE = frozenset(
    {
        "deals",
        "legal_contracts",
        "ops_projects",
        "fin_invoices",
        "payments",
        "fin_quotes",
        "fin_subscriptions",
        "cs_health",
        "cs_renewals",
        "cs_onboarding",
    }
)

# Link columns that have no foreign key: "table.column" → the kind it points at.
DECLARED: dict[str, str] = {
    "gtm_proposals.deal_id": "deal",
    "gtm_proposals.quote_id": "quote",
    "fin_quotes.contact_id": "client",
    "fin_quotes.deal_id": "deal",
    "fin_quotes.invoice_id": "invoice",
    "fin_credit_notes.invoice_id": "invoice",
    "fin_credit_notes.refund_bill_id": "expense",
    "fin_usage_records.contact_id": "client",
    "ops_purchase_orders.vendor_id": "vendor",
    "ops_purchase_orders.project_id": "project",
    "ops_purchase_orders.bill_id": "expense",
    "ops_time_entries.project_id": "project",
    "ops_time_entries.employee_id": "employee",
    "ops_time_entries.contractor_id": "contractor",
    "ops_quality_checks.task_id": "task",
    "ops_quality_checks.project_id": "project",
    "ops_job_margins.project_id": "project",
    "ops_projects.kickoff_event_id": "meeting",
    "ops_tickets.article_id": "article",
    "ops_tickets.product_item_id": "product_item",
    "cs_health.contact_id": "client",
    "cs_renewals.contract_id": "contract",
    "cs_renewals.contact_id": "client",
    "cs_renewals.quote_id": "quote",
    "cs_onboarding.deal_id": "deal",
    "cs_onboarding.contact_id": "client",
    "cs_article_gaps.article_id": "article",
    "legal_signature_requests.contract_id": "contract",
    "legal_obligations.reminder_id": "reminder",
    "admin_purchase_requests.bill_id": "expense",
    "admin_purchase_requests.asset_id": "asset",
    "admin_seat_reviews.asset_id": "asset",
    "admin_trips.employee_id": "employee",
    "people_expense_claims.employee_id": "employee",
    "people_expense_claims.bill_id": "expense",
    "people_candidates.opening_id": "opening",
    "people_openings.hired_employee_id": "employee",
    "people_checklists.employee_id": "employee",
    "people_reviews.employee_id": "employee",
    "gtm_data_requests.contact_id": "person",
    "gtm_outreach.contact_id": "person",
    "gtm_lead_research.contact_id": "person",
    "gtm_meeting_notes.event_id": "meeting",
    "gtm_meeting_notes.deal_id": "deal",
    "gtm_meeting_notes.contact_id": "person",
    "gtm_meeting_preps.event_id": "meeting",
    "gtm_meeting_preps.contact_id": "person",
    "gtm_hygiene_issues.deal_id": "deal",
    "gtm_inbox_items.contact_id": "person",
    "gtm_inbox_items.post_id": "post",
    "gtm_landing_pages.campaign_id": "campaign",
    "gtm_landing_pages.experiment_id": "experiment",
    "gtm_links.campaign_id": "campaign",
    "gtm_links.content_id": "content",
    "gtm_links.post_id": "post",
    "gtm_posts.campaign_id": "campaign",
    "gtm_promo_codes.campaign_id": "campaign",
    "gtm_ad_campaigns.campaign_id": "campaign",
    "gtm_messages.sequence_id": "sequence",
    "gtm_messages.issue_id": "newsletter",
    "gtm_review_asks.contact_id": "client",
    "deals.campaign_id": "campaign",
    "payments.campaign_id": "campaign",
    "strategy_demand_checks.landing_page_id": "landing_page",
    "handshake_meetings.event_id": "meeting",
    "product_bugs.item_id": "product_item",
    "help_items.decision_id": "decision",
}

# Every registered action acts on one kind of object.
ACTION_KIND: dict[str, str] = {
    "admin.access_review": "access",
    "admin.approve_purchase": "purchase_request",
    "admin.approve_travel": "trip",
    "admin.cut_seats": "asset",
    "admin.grant_access": "access",
    "admin.revoke_access": "access",
    "compliance.file": "compliance_item",
    "finance.close_month": "month_close",
    "finance.file_tax": "tax_filing",
    "finance.issue_credit_note": "credit_note",
    "finance.pay_bill": "expense",
    "finance.send_investor_update": "investor_update",
    "finance.send_invoice": "invoice",
    "finance.send_quote": "quote",
    "finance.send_reminder": "invoice",
    "gtm.adjust_goal": "goal",
    "gtm.adopt_brand_book": "brand_book",
    "gtm.ask_for_review": "client",
    "gtm.auto_engage": "channel_account",
    "gtm.create_ad_campaign": "ad_campaign",
    "gtm.increase_ad_budget": "ad_campaign",
    "gtm.offer_discount": "promo_code",
    "gtm.pause_account": "channel_account",
    "gtm.pause_ad": "ad_campaign",
    "gtm.publish_episode": "episode",
    "gtm.publish_landing_page": "landing_page",
    "gtm.publish_manual": "content",
    "gtm.publish_post": "content",
    "gtm.reply_private": "inbox_item",
    "gtm.reply_public": "inbox_item",
    "gtm.reply_review": "review",
    "gtm.send_newsletter": "newsletter",
    "gtm.send_outreach": "person",
    "gtm.send_pitch": "pitch",
    "gtm.send_sequence_step": "message",
    "gtm.start_campaign": "campaign",
    "gtm.update_playbook": "playbook",
    "legal.renew_ip": "ip_asset",
    "legal.send_demand_letter": "invoice",
    "legal.send_for_signature": "contract",
    "legal.sign_contract": "contract",
    "network.a2a.reply": "agent_message",
    "network.a2a.send": "agent_message",
    "network.accept_meeting": "handshake_meeting",
    "network.sign_village_deal": "village_deal",
    "ops.reply_ticket": "ticket",
    "ops.send_purchase_order": "purchase_order",
    "people.approve_leave": "leave_request",
    "people.approve_payroll": "payroll_run",
    "people.send_offer": "candidate",
    "product.publish_site": "site",
    "spine.apps.write": "app_connection",
    "spine.map.own_action": "map",
    "spine.map.private_action": "map",
    "spine.map.change_map": "map",
    "spine.browser.read": "browser_run",
    "spine.browser.submit": "browser_run",
    "spine.calendar.send_invite": "meeting",
    "strategy.change_price": "price_test",  # a price change comes from the pricing work; the book line is its payload
    "strategy.send_board_pack": "board_pack",
    "success.save_customer": "client",
    "success.write_article": "article_gap",
}

# Every pack works on these kinds (the first is its main one).
PACK_KINDS: dict[str, tuple[str, ...]] = {
    "admin.procurement": ("purchase_request", "expense", "vendor"),
    "admin.records": ("document", "backup"),
    "admin.subscriptions": ("asset", "seat_review"),
    "admin.tasks": ("access", "asset", "employee"),
    "admin.travel": ("trip", "employee"),
    "compliance.audit": ("audit_bundle", "document"),
    "compliance.calendar": ("compliance_item", "licence", "rule"),
    "finance.billing": ("invoice", "quote", "project", "subscription"),
    "finance.books": ("journal_entry", "bank_transaction", "month_close", "payment", "expense"),
    "finance.collections": ("invoice", "payment", "client"),
    "finance.credits": ("credit_note", "invoice"),
    "finance.forecast": ("cash_forecast",),
    "finance.investors": ("investor_update",),
    "finance.payables": ("expense", "vendor"),
    "finance.quotes": ("quote", "deal", "client"),
    "finance.reports": ("management_report", "data_room_document"),
    "finance.tax": ("tax_filing",),
    "finance.usage": ("usage_meter", "invoice", "client"),
    "gtm.ads": ("ad_campaign", "campaign"),
    "gtm.brand": ("brand_book",),
    "gtm.campaigns": ("campaign", "promo_code"),
    "gtm.events": ("marketing_event",),
    "gtm.experiments": ("experiment",),
    "gtm.goals": ("goal",),
    "gtm.inbox": ("inbox_item", "person"),
    "gtm.landing": ("landing_page", "tracked_link"),
    "gtm.lead_research": ("lead_research", "person"),
    "gtm.learning": ("playbook",),
    "gtm.meetings": ("meeting_prep", "meeting_note", "meeting", "deal"),
    "gtm.newsletter": ("newsletter", "person"),
    "gtm.nurture": ("message", "sequence", "person", "deal"),
    "gtm.outreach": ("outreach", "person"),
    "gtm.partners": ("partner",),
    "gtm.pipeline": ("deal", "hygiene_issue"),
    "gtm.podcast": ("episode",),
    "gtm.pr": ("pitch",),
    "gtm.proposals": ("proposal", "deal", "quote"),
    "gtm.publisher": ("content", "post"),
    "gtm.reviews": ("review", "client"),
    "gtm.safety": ("channel_account", "crisis"),
    "gtm.speaking": ("talk",),
    "gtm.style_guide": ("brand_book",),
    "gtm.visibility": ("visibility_audit",),
    "legal.collections": ("invoice", "client"),
    "legal.contracts": ("contract", "clause", "obligation"),
    "legal.esign": ("contract", "signature_request"),
    "legal.ip": ("ip_asset",),
    "legal.privacy": ("policy_doc", "data_request"),
    "legal.tasks": ("contract",),
    "network.handshake": ("handshake_meeting",),
    "network.referrals": ("referral",),
    "network.village": ("village_deal", "agent_message"),
    "ops.capacity": ("time_entry", "job_margin", "project"),
    "ops.delivery": ("project", "task"),
    "ops.quality": ("quality_check", "task"),
    "ops.support": ("ticket", "article"),
    "ops.vendors": ("purchase_order", "vendor"),
    "people.claims": ("expense", "employee"),
    "people.contractors": ("contractor", "expense"),
    "people.hiring": ("opening", "candidate"),
    "people.learning": ("course", "hr_policy"),
    "people.leave": ("leave_request", "employee"),
    "people.offboarding": ("employee", "checklist", "access"),
    "people.onboarding": ("employee", "checklist"),
    "people.payroll": ("payroll_run", "employee"),
    "people.reviews": ("performance_review", "employee"),
    "product.analytics": ("analytics_snapshot",),
    "product.bugs": ("product_item", "release"),
    "product.monitoring": ("monitor",),
    "product.website": ("site",),
    "spine.apps": ("app_connection",),
    "spine.map": ("map",),
    "spine.browser": ("browser_run",),
    "spine.calendar": ("meeting", "reminder"),
    "strategy.board": ("board_pack",),
    "strategy.demand": ("demand_check",),
    "strategy.pricing": ("price_test",),
    "strategy.review": ("strategy_review", "objective"),
    "strategy.risks": ("risk",),
    "strategy.scenarios": ("simulation",),
    "success.health": ("customer_health", "client"),
    "success.knowledge": ("article_gap", "article"),
    "success.onboarding": ("customer_onboarding", "client"),
    "success.renewals": ("renewal", "contract", "client"),
}


# ---------------------------------------------------------------- reading the tables


def kind_of(name: str) -> ObjectType | None:
    return BY_KIND.get(ALIASES.get(name, name))


@cache
def model(path: str) -> type[DeclarativeBase]:
    module, _, cls = path.partition(":")
    found: type[DeclarativeBase] = getattr(importlib.import_module(module), cls)
    return found


def table(path: str) -> Table:
    t = model(path).__table__
    assert isinstance(t, Table)
    return t


def key_columns(path: str) -> list[Column[Any]]:
    """How one object of this model is named: its `id`, else its primary key less `business_id` (a pack rule's
    pack)."""
    t = table(path)
    if "id" in t.columns:
        return [t.columns["id"]]
    return [c for c in t.primary_key.columns if c.name != "business_id"]


@cache
def table_kind() -> dict[str, str]:
    import projectx.db.registry  # noqa: F401  (every model, so each foreign key can be followed)

    out: dict[str, str] = {}
    for t in TYPES:
        for path in t.models:
            out.setdefault(table(path).name, t.kind)
    return out | PRIMARY_KIND


_HIDDEN = ("secret", "password", "token", "_hash", "embedding", "search", "sha256", "blob_key", "api_key")


# What the department's own screen asks for the admin role to read, by table, asks for it here too.
ADMINS_ONLY = frozenset(
    {
        "people_employees",
        "people_payroll_runs",
        "people_leave",
        "people_openings",
        "people_candidates",
        "people_contractors",
        "people_checklists",
        "people_reviews",
        "people_courses",
        "people_expense_claims",
        "fin_room_documents",
        "fin_investor_updates",
        "admin_backups",
        "admin_access",
        "map_versions",
    }
)


def may_see(table_name: str, role: str) -> bool:
    from projectx.spine.tenancy.service import role_at_least

    return table_name not in ADMINS_ONLY or role_at_least(role, "admin")


def _hidden(column: Column[Any]) -> bool:
    name = column.name
    return (
        name in ("id", "business_id")
        or any(h in name for h in _HIDDEN)
        or type(column.type).__name__ in ("TSVECTOR", "LargeBinary", "Vector", "VECTOR")
    )


@dataclass(frozen=True)
class Link:
    source: str  # the kind the column belongs to
    model: str
    column: str
    to: str  # the kind it points at
    to_table: str


@cache
def links() -> tuple[Link, ...]:
    """Every arrow of the graph: (kind, model, column) → kind. Foreign keys first, then the declared columns."""
    kinds = table_kind()
    out: list[Link] = []
    for t in TYPES:
        for path in t.models:
            tbl = table(path)
            for col in tbl.columns:
                if col.name == "business_id" or _hidden(col):
                    continue
                target: str | None = None
                to_table = ""
                declared = DECLARED.get(f"{tbl.name}.{col.name}")
                if declared is not None:
                    target, to_table = declared, table(BY_KIND[declared].models[0]).name
                elif col.foreign_keys:
                    to_table = next(iter(col.foreign_keys)).column.table.name
                    target = kinds.get(to_table)
                elif col.name == "decision_id" or col.name.endswith("_decision_id"):
                    target, to_table = "decision", "decisions"
                if target is None:
                    continue
                if to_table == "contacts" and tbl.name in CLIENT_SIDE:
                    target = "client"
                out.append(Link(t.kind, path, col.name, target, to_table))
    return tuple(out)


@cache
def _links_by_column() -> dict[tuple[str, str], Link]:
    return {(x.model, x.column): x for x in links()}


def column_type(path: str, column: Column[Any]) -> dict[str, Any]:
    """How a property reads: money (with the column that holds its currency), a date, a status, a link, or plain."""
    t = table(path)
    link = _links_by_column().get((path, column.name))
    if link is not None:
        return {"type": "link", "to": link.to}
    name = column.name
    if name.endswith("_minor") or name.endswith("_cents"):
        return {"type": "money", "currency": "currency" if "currency" in t.columns else None}
    if isinstance(column.type, DateTime):
        return {"type": "datetime"}
    if isinstance(column.type, Date):
        return {"type": "date"}
    if name in ("status", "stage", "stage_key", "mode"):
        return {"type": "status"}
    if name.endswith("_id"):
        return {"type": "reference"}
    return {"type": "value"}


def properties(path: str) -> list[dict[str, Any]]:
    return [{"name": c.name, **column_type(path, c)} for c in table(path).columns if not _hidden(c)]


@cache
def actions_by_kind() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for action, kind in sorted(ACTION_KIND.items()):
        out.setdefault(kind, []).append(action)
    return out


@cache
def packs_by_kind() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for pack, kinds in sorted(PACK_KINDS.items()):
        for kind in kinds:
            out.setdefault(kind, []).append(pack)
    return out


def types_view() -> list[dict[str, Any]]:
    """The map of object types, with what each carries: properties, links both ways, actions and packs."""
    out = []
    for t in TYPES:
        out.append(
            {
                "kind": t.kind,
                "title": t.title,
                "department": t.department,
                "what": t.what,
                "on_cash_loop": t.on_cash_loop,
                "tables": [table(p).name for p in t.models],
                "properties": {table(p).name: properties(p) for p in t.models},
                "links": [
                    {"via": f"{table(x.model).name}.{x.column}", "to": x.to} for x in links() if x.source == t.kind
                ],
                "linked_from": [
                    {"kind": x.source, "via": f"{table(x.model).name}.{x.column}"} for x in links() if x.to == t.kind
                ],
                "actions": actions_by_kind().get(t.kind, []),
                "packs": packs_by_kind().get(t.kind, []),
            }
        )
    return out
