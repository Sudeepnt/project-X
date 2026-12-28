"""The kinds of work a business can sell, and the words that show it.

Each entry has the words that give it away in the name of something sold, in a deal's title or in a story, and the
general words we send to outside sources to look for news about it. A business's own words never leave; these do.

To add a kind of work: `register(Work(...))` here or from a department's module. Words are matched whole, at the start
of a word ("translat" finds "translation" and "translator"), in any case.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property


@dataclass(frozen=True)
class Work:
    key: str
    name: str  # plain words, shown to people: "you sell ..."
    words: tuple[str, ...]
    search: tuple[str, ...]  # what is sent to outside sources, in general words
    not_words: tuple[str, ...] = field(default=())  # words that mean something else

    @cached_property
    def pattern(self) -> re.Pattern[str]:
        return re.compile(r"(?<![a-z])(?:" + "|".join(re.escape(w) for w in self.words) + ")", re.I)

    @cached_property
    def but_not(self) -> re.Pattern[str] | None:
        if not self.not_words:
            return None
        return re.compile(r"(?<![a-z])(?:" + "|".join(re.escape(w) for w in self.not_words) + ")", re.I)

    def in_text(self, text: str) -> bool:
        return bool(self.pattern.search(text)) and not (self.but_not and self.but_not.search(text))


_WORK: dict[str, Work] = {}


def register(w: Work) -> Work:
    if w.key in _WORK and _WORK[w.key] != w:
        raise ValueError(f"kind of work {w.key!r} registered twice")
    if any(len(s) > 60 for s in w.search):
        raise ValueError("search words are short")
    _WORK[w.key] = w
    return w


def all_work() -> list[Work]:
    return sorted(_WORK.values(), key=lambda w: w.name.lower())


def get(key: str) -> Work | None:
    return _WORK.get(key)


def name_of(key: str) -> str:
    w = _WORK.get(key)
    return w.name if w else key.removeprefix("words:")


def kinds_in(text: str) -> list[str]:
    """The kinds of work this text is about, most words first."""
    found = [(len(w.pattern.findall(text)), k) for k, w in _WORK.items() if w.in_text(text)]
    return [k for _, k in sorted(found, key=lambda x: (-x[0], x[1]))]


def phrase_in(phrase: str, text: str) -> bool:
    """Someone's own words to watch: every word of them has to be there (its start is enough)."""
    parts = [p for p in re.split(r"[^\w]+", phrase.lower()) if len(p) > 1]
    low = text.lower()
    return bool(parts) and all(re.search(rf"(?<!\w){re.escape(p)}", low) for p in parts)


for _w in (
    Work(
        "bookkeeping",
        "Bookkeeping",
        (
            "bookkeep",
            "book keeping",
            "ledger",
            "reconcil",
            "accounts payable",
            "accounts receivable",
            "month-end",
            "month end",
        ),
        ("AI bookkeeping", "AI accounting software"),
    ),
    Work(
        "accounting",
        "Accounting and tax",
        (
            "accounting",
            "accountan",
            "tax return",
            "tax filing",
            "gst return",
            "vat return",
            "audit prep",
            "annual accounts",
        ),
        ("AI tax filing", "AI accountant"),
    ),
    Work("payroll", "Payroll", ("payroll", "payslip"), ("AI payroll",)),
    Work(
        "data_entry",
        "Data entry",
        ("data entry", "data-entry", "typing", "form filling", "digitis", "digitiz"),
        ("AI data entry",),
    ),
    Work(
        "data_extraction",
        "Data extraction",
        (
            "data extraction",
            "extract data",
            "document processing",
            "ocr",
            "invoice extraction",
            "scrap",
            "web scraping",
            "data capture",
        ),
        ("AI data extraction", "AI web scraping"),
    ),
    Work(
        "data_lists",
        "Data and lead lists",
        (
            "lead list",
            "leads list",
            "list of leads",
            "buyer list",
            "company list",
            "business list",
            "mailing list",
            "contact list",
            "contact data",
            "business data",
            "lead database",
            "company database",
            "email list",
            "b2b data",
            "company data",
            "prospect list",
            "list building",
            "data enrichment",
            "database of",
            "data set",
            "dataset",
            "selling data",
            "data provider",
        ),
        ("AI lead generation", "B2B contact data"),
    ),
    Work(
        "data_labelling",
        "Data labelling",
        ("data label", "annotation", "annotat", "tagging images"),
        ("AI data labeling",),
    ),
    Work(
        "data_analysis",
        "Data analysis and reports",
        (
            "data analy",
            "dashboard",
            "business intelligence",
            "reporting service",
            "power bi",
            "tableau",
            "data visuali",
        ),
        ("AI data analyst",),
    ),
    Work(
        "market_research",
        "Market research",
        (
            "market research",
            "market report",
            "market study",
            "industry report",
            "research report",
            "competitor analysis",
            "competitive intelligence",
            "survey",
        ),
        ("AI market research",),
    ),
    Work(
        "copywriting",
        "Writing and copy",
        (
            "copywrit",
            "blog post",
            "article writing",
            "content writing",
            "ghostwrit",
            "product description",
            "white paper",
            "case stud",
        ),
        ("AI copywriting",),
    ),
    Work(
        "editing_text",
        "Editing and proofreading",
        ("proofread", "copy edit", "copyedit", "line edit"),
        ("AI proofreading",),
    ),
    Work(
        "translation",
        "Translation",
        ("translat", "locali", "interpret", "subtitl"),
        ("AI translation",),
        ("interpreting data",),
    ),
    Work(
        "transcription",
        "Transcription",
        ("transcri", "caption", "minutes of meeting", "meeting notes"),
        ("AI transcription", "AI meeting notes"),
    ),
    Work(
        "voice_over",
        "Voice-over and audio",
        ("voice over", "voice-over", "voiceover", "narrat", "podcast edit", "audio edit"),
        ("AI voice over",),
    ),
    Work(
        "graphic_design",
        "Graphic design",
        (
            "graphic design",
            "logo",
            "brand identity",
            "branding",
            "brochure",
            "flyer",
            "banner design",
            "poster",
            "packaging design",
            "business card",
        ),
        ("AI logo design", "AI design tool"),
    ),
    Work(
        "illustration",
        "Illustration and images",
        ("illustrat", "image generation", "stock image", "photo edit", "photo retouch", "product photo"),
        ("AI image generator", "AI product photos"),
    ),
    Work("photography", "Photography", ("photograph", "photoshoot", "photo shoot", "headshot"), ("AI headshots",)),
    Work(
        "video",
        "Video making and editing",
        (
            "video edit",
            "video production",
            "videograph",
            "motion graphic",
            "animation",
            "explainer video",
            "reels",
            "youtube edit",
            "short video",
        ),
        ("AI video editing", "AI video generator"),
    ),
    Work(
        "presentations",
        "Presentations",
        ("presentation design", "pitch deck", "slide deck", "powerpoint"),
        ("AI presentation maker",),
    ),
    Work(
        "web_design",
        "Websites",
        (
            "website",
            "web design",
            "web develop",
            "landing page",
            "wordpress",
            "webflow",
            "shopify",
            "wix",
            "online store",
        ),
        ("AI website builder",),
    ),
    Work(
        "app_development",
        "Software and apps",
        (
            "software develop",
            "app develop",
            "mobile app",
            "web app",
            "mvp",
            "custom software",
            "coding",
            "api integration",
        ),
        ("AI app builder", "AI coding agent"),
    ),
    Work(
        "software_testing",
        "Software testing",
        ("software test", "qa test", "quality assurance", "test automation", "manual testing"),
        ("AI software testing",),
    ),
    Work(
        "ux_design",
        "App and screen design",
        ("ux", "ui design", "ui/ux", "wireframe", "prototype", "figma"),
        ("AI UI design",),
    ),
    Work(
        "seo",
        "Search ranking (SEO)",
        ("seo", "search engine opti", "backlink", "keyword research", "link building"),
        ("AI SEO tool",),
    ),
    Work(
        "social_media",
        "Social media",
        ("social media", "instagram", "linkedin post", "community manage", "content calendar", "influencer"),
        ("AI social media manager",),
    ),
    Work(
        "ads",
        "Ads",
        (
            "google ads",
            "meta ads",
            "facebook ads",
            "ppc",
            "paid ads",
            "ad campaign",
            "ads manage",
            "performance marketing",
            "media buying",
        ),
        ("AI ad creative", "AI ads manager"),
    ),
    Work(
        "email_marketing",
        "Email marketing",
        ("email marketing", "newsletter", "email campaign", "drip campaign", "cold email"),
        ("AI email marketing",),
    ),
    Work(
        "marketing",
        "Marketing",
        (
            "digital marketing",
            "marketing strategy",
            "marketing retainer",
            "growth marketing",
            "inbound marketing",
            "marketing service",
            "go-to-market",
        ),
        ("AI marketing agent",),
    ),
    Work(
        "sales_calls",
        "Sales calls and appointments",
        ("cold call", "telemarket", "appointment setting", "lead generation", "sales develop", "outbound", "telesales"),
        ("AI sales agent", "AI cold calling"),
    ),
    Work(
        "customer_support",
        "Customer support",
        (
            "customer support",
            "customer service",
            "help desk",
            "helpdesk",
            "call cent",
            "contact cent",
            "live chat",
            "chat support",
            "answering service",
        ),
        ("AI customer support agent", "AI voice agent"),
    ),
    Work(
        "virtual_assistant",
        "Assistant and admin work",
        (
            "virtual assist",
            "executive assist",
            "admin support",
            "administrative",
            "inbox manage",
            "calendar manage",
            "back office",
            "back-office",
        ),
        ("AI personal assistant agent",),
    ),
    Work(
        "recruiting",
        "Recruiting",
        ("recruit", "headhunt", "talent acquisition", "resume screen", "cv screen", "staffing", "candidate sourcing"),
        ("AI recruiting",),
    ),
    Work(
        "cv_writing",
        "CVs and applications",
        ("resume writ", "cv writ", "cover letter", "career coach"),
        ("AI resume builder",),
    ),
    Work(
        "training",
        "Training and courses",
        ("training", "online course", "e-learning", "elearning", "workshop", "course creation", "instructional design"),
        ("AI course creator",),
        ("training data",),
    ),
    Work("tutoring", "Tutoring", ("tutor", "homework", "exam prep", "language lesson"), ("AI tutor",)),
    Work(
        "legal_documents",
        "Legal documents",
        (
            "contract draft",
            "contract review",
            "legal document",
            "legal draft",
            "nda",
            "terms and conditions",
            "privacy policy",
            "company registration",
        ),
        ("AI contract review", "AI legal assistant"),
    ),
    Work(
        "compliance",
        "Compliance",
        ("compliance", "iso 27001", "soc 2", "gdpr", "certification support"),
        ("AI compliance automation",),
    ),
    Work(
        "insurance_claims",
        "Claims and insurance paperwork",
        ("claims process", "insurance claim", "medical billing", "medical coding"),
        ("AI medical billing", "AI claims processing"),
    ),
    Work(
        "architecture",
        "Architecture and interiors",
        ("architect", "interior design", "floor plan", "3d render", "home staging", "landscape design"),
        ("AI interior design", "AI floor plan"),
        ("software architect",),
    ),
    Work(
        "engineering_drawings",
        "Drawings and models",
        ("cad ", "autocad", "engineering drawing", "3d model", "bim ", "drafting service"),
        ("AI CAD",),
    ),
    Work(
        "travel", "Travel planning", ("travel plan", "itinerar", "tour package", "travel agen"), ("AI travel planner",)
    ),
    Work("events", "Events", ("event plan", "event manage", "wedding plan"), ("AI event planning",)),
    Work(
        "consulting",
        "Consulting and advice",
        ("consulting", "consultan", "advisory", "strategy session", "business plan", "financial model"),
        ("AI business consultant", "AI business plan"),
    ),
    Work(
        "procurement",
        "Buying and sourcing",
        ("procurement", "sourcing agent", "vendor manage", "supplier search"),
        ("AI procurement",),
    ),
    Work(
        "ecommerce_operations",
        "Online shop operations",
        (
            "product listing",
            "catalogue manage",
            "catalog manage",
            "amazon listing",
            "marketplace manage",
            "order processing",
        ),
        ("AI product listing",),
    ),
):
    register(_w)
