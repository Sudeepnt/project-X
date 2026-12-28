"""The kinds of work a business can sell, and the words that show it.

Each entry has the words that give it away in the name of something sold, in a deal's title or in a story, and the
general words we send to outside sources to look for news about it. A business's own words never leave; these do.

To add a kind of work: `register(Work(...))` here or from a department's module. Words are matched whole, at the start
of a word ("translat" finds "translation" and "translator"), in any case.

What a business sells is read with `kinds_in`; a story from outside with `kinds_told`, which leaves out the words that
mean too many things there. Both lists were tried on a month of real releases: see `tests/test_world.py`.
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
    # A story uses words more loosely than a price list. "Training" on a price list is a course; in a story it is
    # mostly the training of a model. These of `words` prove nothing in a story by themselves.
    loose: tuple[str, ...] = ()
    does: tuple[str, ...] = ()  # how a tool that does this work is described, beside `words`

    @cached_property
    def pattern(self) -> re.Pattern[str]:
        return re.compile(r"(?<![a-z])(?:" + "|".join(re.escape(w) for w in self.words) + ")", re.I)

    @cached_property
    def but_not(self) -> re.Pattern[str] | None:
        if not self.not_words:
            return None
        return re.compile(r"(?<![a-z])(?:" + "|".join(re.escape(w) for w in self.not_words) + ")", re.I)

    @cached_property
    def told(self) -> re.Pattern[str]:
        words = [w for w in self.words if w not in self.loose] + list(self.does)
        return re.compile(r"(?<![a-z])(?:" + "|".join(re.escape(w) for w in words) + ")", re.I)

    def in_text(self, text: str) -> bool:
        return bool(self.pattern.search(text)) and not (self.but_not and self.but_not.search(text))

    def in_story(self, text: str) -> bool:
        return bool(self.told.search(text)) and not (self.but_not and self.but_not.search(text))


_WORK: dict[str, Work] = {}


def register(w: Work) -> Work:
    if w.key in _WORK and _WORK[w.key] != w:
        raise ValueError(f"kind of work {w.key!r} registered twice")
    if any(len(s) > 60 for s in w.search):
        raise ValueError("search words are short")
    if set(w.loose) - set(w.words):
        raise ValueError(f"{w.key}: `loose` picks from `words`")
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


def kinds_told(text: str, times: int = 1) -> list[str]:
    """The kinds of work a story is plainly about: only the words that mean this work wherever they are read, said at
    least `times` times."""
    found = [(n, k) for k, w in _WORK.items() if w.in_story(text) and (n := len(w.told.findall(text))) >= times]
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
        loose=("ledger", "reconcil"),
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
        does=("tax prep", "file your taxes", "files your taxes", "do your taxes", "does your taxes"),
    ),
    Work("payroll", "Payroll", ("payroll", "payslip"), ("AI payroll",)),
    Work(
        "data_entry",
        "Data entry",
        ("data entry", "data-entry", "typing", "form filling", "digitis", "digitiz"),
        ("AI data entry",),
        loose=("typing",),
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
        loose=("scrap",),
        does=("scrapes ", "scraper", "extracts data"),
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
        loose=("business data", "company data", "mailing list", "email list", "database of", "data set", "dataset"),
        does=("finds leads", "find leads", "b2b leads", "sales leads", "lead finder"),
    ),
    Work(
        "data_labelling",
        "Data labelling",
        ("data label", "annotation", "annotat", "tagging images"),
        ("AI data labeling",),
        loose=("annotation", "annotat"),
        does=("data annotat", "annotation tool"),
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
        loose=("dashboard", "tableau"),
        does=("data analyst", "bi tool", "dashboard builder"),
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
        loose=("survey",),
        does=("survey builder", "survey tool"),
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
        loose=("blog post", "white paper", "case stud"),
        does=("blog writer", "writes blog", "content writer", "writes your content"),
    ),
    Work(
        "editing_text",
        "Editing and proofreading",
        ("proofread", "copy edit", "copyedit", "line edit"),
        ("AI proofreading",),
        does=("grammar check",),
    ),
    Work(
        "translation",
        "Translation",
        ("translat", "locali", "interpret", "subtitl"),
        ("AI translation",),
        ("interpreting data",),
        loose=("locali", "interpret"),
    ),
    Work(
        "transcription",
        "Transcription",
        ("transcri", "caption", "minutes of meeting", "meeting notes"),
        ("AI transcription", "AI meeting notes"),
        loose=("caption", "transcri"),
        does=("transcription", "transcribe", "transcribing", "auto caption", "auto-caption", "captions for"),
    ),
    Work(
        "voice_over",
        "Voice-over and audio",
        ("voice over", "voice-over", "voiceover", "narrat", "podcast edit", "audio edit"),
        ("AI voice over",),
        loose=("narrat",),
        does=("text to speech", "text-to-speech", "voice clon"),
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
        loose=("logo", "branding", "flyer", "poster", "brochure"),
        does=("logo maker", "logo design", "logo generator", "poster maker"),
    ),
    Work(
        "illustration",
        "Illustration and images",
        ("illustrat", "image generation", "stock image", "photo edit", "photo retouch", "product photo"),
        ("AI image generator", "AI product photos"),
        loose=("illustrat",),
        does=("image generat", "ai image", "ai photo", "photo editor"),
    ),
    Work(
        "photography",
        "Photography",
        ("photograph", "photoshoot", "photo shoot", "headshot"),
        ("AI headshots",),
        loose=("photograph",),
        does=("ai photoshoot",),
    ),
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
        loose=("animation", "reels"),
        does=("video generat", "video creat", "ai video"),
    ),
    Work(
        "presentations",
        "Presentations",
        ("presentation design", "pitch deck", "slide deck", "powerpoint"),
        ("AI presentation maker",),
        loose=("powerpoint",),
        does=("presentation maker", "ai presentation", "ai slides", "makes slides"),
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
        loose=("website", "landing page", "wordpress", "webflow", "shopify", "wix"),
        does=(
            "website builder",
            "site builder",
            "builds websites",
            "build websites",
            "build a website",
            "landing page builder",
        ),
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
        loose=("software develop", "app develop", "mobile app", "web app", "mvp", "coding"),
        does=("app builder", "builds apps", "build apps", "builds your app", "no-code", "no code"),
    ),
    Work(
        "software_testing",
        "Software testing",
        ("software test", "qa test", "quality assurance", "test automation", "manual testing"),
        ("AI software testing",),
        does=("tests your app", "qa agent", "ai tester"),
    ),
    Work(
        "ux_design",
        "App and screen design",
        ("ux", "ui design", "ui/ux", "wireframe", "prototype", "figma"),
        ("AI UI design",),
        loose=("ux", "prototype", "figma", "wireframe"),
        does=("designs interfaces", "interface design"),
    ),
    Work(
        "seo",
        "Search ranking (SEO)",
        ("seo", "search engine opti", "backlink", "keyword research", "link building"),
        ("AI SEO tool",),
        loose=("backlink",),
    ),
    Work(
        "social_media",
        "Social media",
        ("social media", "instagram", "linkedin post", "community manage", "content calendar", "influencer"),
        ("AI social media manager",),
        loose=("instagram", "influencer"),
        does=("social posts", "ugc "),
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
        loose=("ppc",),
    ),
    Work(
        "email_marketing",
        "Email marketing",
        ("email marketing", "newsletter", "email campaign", "drip campaign", "cold email"),
        ("AI email marketing",),
        loose=("newsletter",),
        does=("newsletter writer", "writes newsletters"),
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
        does=("marketing agent", "marketing automation"),
    ),
    Work(
        "sales_calls",
        "Sales calls and appointments",
        ("cold call", "telemarket", "appointment setting", "lead generation", "sales develop", "outbound", "telesales"),
        ("AI sales agent", "AI cold calling"),
        loose=("outbound",),
        does=("sales agent", "ai sdr", "ai caller", "sales outreach"),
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
        does=("support agent", "support bot", "ai receptionist", "phone agent", "alternative to zendesk"),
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
        loose=("administrative",),
        does=("personal assistant", "email assistant"),
    ),
    Work(
        "recruiting",
        "Recruiting",
        ("recruit", "headhunt", "talent acquisition", "resume screen", "cv screen", "staffing", "candidate sourcing"),
        ("AI recruiting",),
        loose=("staffing",),
        does=("hiring agent",),
    ),
    Work(
        "cv_writing",
        "CVs and applications",
        ("resume writ", "cv writ", "cover letter", "career coach"),
        ("AI resume builder",),
        does=("resume builder", "cv maker", "resume maker"),
    ),
    Work(
        "training",
        "Training and courses",
        ("training", "online course", "e-learning", "elearning", "workshop", "course creation", "instructional design"),
        ("AI course creator",),
        ("training data",),
        loose=("training", "workshop"),
        does=(
            "training course",
            "course creator",
            "course builder",
            "corporate training",
            "employee training",
            "staff training",
        ),
    ),
    Work(
        "tutoring",
        "Tutoring",
        ("tutor", "homework", "exam prep", "language lesson"),
        ("AI tutor",),
        loose=("tutor", "homework"),
        does=("ai tutor", "tutoring", "personal tutor", "math tutor", "language tutor"),
    ),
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
        loose=("nda", "terms and conditions", "privacy policy"),
        does=("legal assistant", "ai lawyer", "ai legal", "reviews contracts"),
    ),
    Work(
        "compliance",
        "Compliance",
        ("compliance", "iso 27001", "soc 2", "gdpr", "certification support"),
        ("AI compliance automation",),
        loose=("gdpr",),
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
        loose=("architect",),
    ),
    Work(
        "engineering_drawings",
        "Drawings and models",
        ("cad ", "autocad", "engineering drawing", "3d model", "bim ", "drafting service"),
        ("AI CAD",),
        loose=("3d model", "cad "),
        does=("ai cad", "cad software", "cad tool", "browser cad", "text to cad", "text-to-cad"),
    ),
    Work(
        "travel",
        "Travel planning",
        ("travel plan", "itinerar", "tour package", "travel agen"),
        ("AI travel planner",),
        does=("trip plan", "travel agent"),
    ),
    Work("events", "Events", ("event plan", "event manage", "wedding plan"), ("AI event planning",)),
    Work(
        "consulting",
        "Consulting and advice",
        ("consulting", "consultan", "advisory", "strategy session", "business plan", "financial model"),
        ("AI business consultant", "AI business plan"),
        loose=("advisory",),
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
