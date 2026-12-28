"""Legal packs beyond the contract tracker (blueprint §6 legal: "templates and clause library; drafting and redlines;
e-signature; trademarks and IP; privacy and policies"; graded by turnaround time and missed obligations).

- Clause library. Clauses the business stands behind, each with its preferred wording and the wordings it can accept.
  Templates pull clauses in with ``{{clause:key}}``.
- Redlines. Every version of a contract is kept. When the other side sends theirs back, the changes are listed in
  code (a line diff) and every library clause is checked: kept, changed to an acceptable wording, or changed beyond
  what's acceptable (flagged for a person). Accepting a version makes it the contract's text.
- E-signature. The free default is built in: each signer gets a signed link, sees the document and its fingerprint
  (SHA-256), types their name and agrees. Name, time, address and fingerprint are kept as the audit trail. When
  everyone has signed the contract is in force. Sending for signature asks first. DocuSign and others plug in as
  providers once connected.
- Trademarks and IP. A register of marks, patents, designs and domains with renewal dates; renewals become tasks for a
  person ahead of time, with the new date recorded when done.
- Privacy and policies. A privacy policy, terms and a cookie notice written from the business's own facts and the
  tools it has connected (its sub-processors), versioned and served at a public address. Requests to see or erase
  personal data are handled by the existing data-request flow.
"""

from __future__ import annotations

import difflib
import hashlib
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, Index, Integer, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel import keys
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.time import today_in, utcnow
from projectx.kernel.words import count
from projectx.modules.legal.models import Contract
from projectx.services import Services
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.lifecycle import queue_email
from projectx.spine.policy.actions import ActionType, Ask, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("legal")
ACCEPTABLE_RATIO = 0.9  # how close a changed clause must be to an acceptable wording
IP_LEAD_DAYS = 90
POLICY_KINDS = ("privacy", "terms", "cookies")

SEND_FOR_SIGNATURE = register_action(
    ActionType(
        key="legal.send_for_signature",
        module="legal",
        pack="legal.esign",
        title="Send a contract for signature",
        yes="Approve and send",
        description="Email each signer a link to read and sign the contract.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
    )
)
RENEW_IP = register_action(
    ActionType(
        key="legal.renew_ip",
        module="legal",
        pack="legal.ip",
        title="Renew a trademark, patent, design or domain",
        description="A person (or the legal professional on the desk) files the renewal and records the new date.",
        default_level=Level.DRAFT,
        max_level=Level.DRAFT,
        reversible=False,
        asks=(Ask("new_renewal_due", "Next renewal date", "date"),),
    )
)


class Clause(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "legal_clauses"
    __table_args__ = (Index("uq_legal_clause_key", "business_id", "key", unique=True),)

    key: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(200))
    preferred: Mapped[str] = mapped_column(Text)
    acceptable: Mapped[list[Any]] = mapped_column(default=list)  # other wordings we can live with
    must_have: Mapped[bool] = mapped_column(default=True)


class ContractVersion(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "legal_contract_versions"
    __table_args__ = (Index("uq_legal_version", "business_id", "contract_id", "version", unique=True),)

    contract_id: Mapped[uuid.UUID]
    version: Mapped[int] = mapped_column(Integer)
    author: Mapped[str] = mapped_column(String(12))  # us | them
    body: Mapped[str] = mapped_column(Text)
    diff: Mapped[list[Any]] = mapped_column(default=list)
    review: Mapped[list[Any]] = mapped_column(default=list)  # per clause: kept | acceptable | flagged | removed
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | accepted | superseded


class SignatureRequest(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "legal_signature_requests"

    contract_id: Mapped[uuid.UUID]
    document_sha256: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(20), default="builtin")
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | sent | completed | void
    decision_id: Mapped[uuid.UUID | None]
    completed_at: Mapped[datetime | None]


class Signer(IdMixin, TenantMixin, TimestampMixin, Base):
    """Personal data (name, email, address) stays here, never in the ledger."""

    __tablename__ = "legal_signers"

    request_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320))
    signed_name: Mapped[str | None] = mapped_column(String(200))
    signed_at: Mapped[datetime | None]
    signed_ip: Mapped[str | None] = mapped_column(String(64))
    signed_sha256: Mapped[str | None] = mapped_column(String(64))


class IpAsset(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "legal_ip_assets"

    kind: Mapped[str] = mapped_column(String(12))  # trademark | patent | design | copyright | domain
    name: Mapped[str] = mapped_column(String(200))
    number: Mapped[str] = mapped_column(String(100), default="")
    jurisdiction: Mapped[str] = mapped_column(String(60), default="")
    classes: Mapped[list[Any]] = mapped_column(default=list)
    status: Mapped[str] = mapped_column(String(12), default="registered")  # filed | registered | lapsed
    renewal_due: Mapped[date | None] = mapped_column(Date)
    renewal_decision_id: Mapped[uuid.UUID | None]


class PolicyDoc(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "legal_policy_docs"
    __table_args__ = (Index("uq_legal_policy_version", "business_id", "kind", "version", unique=True),)

    kind: Mapped[str] = mapped_column(String(12))  # privacy | terms | cookies
    version: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime | None]


class LegalEvent(EventData):
    ref_id: str
    status: str
    flagged: int | None = None


for _k, _d in (
    ("legal.redline.reviewed", "The other side's changes were compared with the clause library"),
    ("legal.version.accepted", "A contract version was accepted as the text"),
    ("legal.signature.sent", "A contract was sent for signature"),
    ("legal.signature.signed", "A signer signed"),
    ("legal.signature.completed", "Everyone signed; the contract is in force"),
    ("legal.ip.renewal_due", "A trademark, patent, design or domain renewal is coming up"),
    ("legal.ip.renewed", "An IP renewal was filed and its new date recorded"),
    ("legal.policy.published", "A privacy policy, terms or cookie notice version was published"),
):
    register_event(_k, _d, LegalEvent)


async def _emit(
    session: AsyncSession,
    business_id: uuid.UUID,
    type_: str,
    kind: str,
    ref: uuid.UUID,
    status: str,
    flagged: int | None = None,
) -> None:
    await append(
        session,
        business_id=business_id,
        type=type_,
        actor=AGENT,
        subject=(kind, ref),
        data={"ref_id": str(ref), "status": status, "flagged": flagged},
    )


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# ---------------------------------------------------------------- clauses and templates

CLAUSE_TAG = re.compile(r"\{\{clause:([a-z0-9_.-]+)\}\}")


async def expand_clauses(session: AsyncSession, text: str) -> str:
    keys = set(CLAUSE_TAG.findall(text))
    if not keys:
        return text
    found = {c.key: c for c in (await session.execute(select(Clause).where(Clause.key.in_(keys)))).scalars()}
    missing = keys - set(found)
    if missing:
        raise ValidationFailed(f"No clause called {', '.join(sorted(missing))}")
    return CLAUSE_TAG.sub(lambda m: f"{found[m.group(1)].title}\n{found[m.group(1)].preferred}", text)


# ---------------------------------------------------------------- versions and redlines


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _best_match(paragraphs: list[str], wording: str) -> float:
    target = _norm(wording)
    return max((difflib.SequenceMatcher(None, _norm(p), target).ratio() for p in paragraphs), default=0.0)


def review_clauses(body: str, clauses: list[Clause]) -> list[dict[str, Any]]:
    """Each library clause against the new text: kept as preferred, an acceptable wording, or flagged."""
    paragraphs = [p for p in re.split(r"\n\s*\n|\n", body) if p.strip()]
    out = []
    for c in clauses:
        preferred = _best_match(paragraphs, c.preferred)
        if preferred >= 0.98:
            verdict = "kept"
        elif any(_best_match(paragraphs, alt) >= 0.98 for alt in c.acceptable) or preferred >= ACCEPTABLE_RATIO:
            verdict = "acceptable"
        elif preferred < 0.5:
            verdict = "removed" if c.must_have else "absent"
        else:
            verdict = "flagged"
        out.append({"clause": c.key, "title": c.title, "verdict": verdict, "closeness": round(preferred, 2)})
    return out


async def add_version(
    session: AsyncSession, business: Business, contract_id: uuid.UUID, *, body: str, author: str
) -> ContractVersion:
    c = await session.get(Contract, contract_id, with_for_update=True)
    if c is None:
        raise NotFound("Contract not found")
    if c.status != "draft":
        raise Conflict("Only a draft contract can change")
    last = await session.scalar(
        select(ContractVersion)
        .where(ContractVersion.contract_id == c.id)
        .order_by(ContractVersion.version.desc())
        .limit(1)
    )
    if last is None:  # the first draft is version 1
        last = ContractVersion(
            business_id=business.id, contract_id=c.id, version=1, author="us", body=c.body, status="accepted"
        )
        session.add(last)
        await session.flush()
    previous = last.body
    diff = list(difflib.unified_diff(previous.splitlines(), body.splitlines(), "before", "after", lineterm="", n=1))[
        :400
    ]
    clauses = list((await session.execute(select(Clause))).scalars())
    review = review_clauses(body, clauses)
    if last.status == "open":
        last.status = "superseded"
    v = ContractVersion(
        business_id=business.id,
        contract_id=c.id,
        version=last.version + 1,
        author=author,
        body=body,
        diff=diff,
        review=review,
    )
    session.add(v)
    await session.flush()
    flagged = sum(r["verdict"] in ("flagged", "removed") for r in review)
    await _emit(session, business.id, "legal.redline.reviewed", "contract", c.id, "open", flagged)
    return v


async def accept_version(session: AsyncSession, business: Business, version_id: uuid.UUID) -> ContractVersion:
    v = await session.get(ContractVersion, version_id, with_for_update=True)
    if v is None:
        raise NotFound("Version not found")
    if v.status != "open":
        raise Conflict(f"This version is {v.status}")
    c = await session.get(Contract, v.contract_id, with_for_update=True)
    assert c is not None
    c.body, v.status = v.body, "accepted"
    await _emit(session, business.id, "legal.version.accepted", "contract", c.id, f"v{v.version}")
    return v


# ---------------------------------------------------------------- e-signature


def sign_url(services: Services, business_id: uuid.UUID, signer_id: uuid.UUID) -> str:
    from projectx.modules.finance.payments import _sign

    token = _sign(keys.signing(services.settings, "link"), "esign", business_id, signer_id)
    # The page a signer reads is part of the web app, like a quote's page.
    return f"{services.settings.web_url}/sign/{token}"


def signer_ids(services: Services, token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    from projectx.modules.finance.payments import _unsign

    return _unsign(keys.checking(services.settings, "link"), "esign", token)


async def request_signatures(
    session: AsyncSession, business: Business, contract_id: uuid.UUID, signers: list[tuple[str, str]]
) -> SignatureRequest:
    c = await session.get(Contract, contract_id)
    if c is None:
        raise NotFound("Contract not found")
    if c.status != "draft":
        raise Conflict("This contract is already signed or closed")
    if not c.body.strip():
        raise ValidationFailed("There's no text to sign")
    if not signers:
        raise ValidationFailed("Who signs?")
    req = SignatureRequest(business_id=business.id, contract_id=c.id, document_sha256=sha256(c.body))
    session.add(req)
    await session.flush()
    for name, email in signers:
        session.add(
            Signer(business_id=business.id, request_id=req.id, name=name[:200], email=email.strip().lower()[:320])
        )
    res = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=SEND_FOR_SIGNATURE.key,
            title=f"Send “{c.title}” to {count(len(signers), 'person', 'people')}",
            summary=", ".join(n for n, _ in signers)[:300],
            payload={"request_id": str(req.id)},
            preview={"body": c.body[:5000], "sha256": req.document_sha256},
            why_now="The text is ready to sign.",
            if_no="Nothing is sent.",
            subject=("contract", c.id),
            requested_by="pack:legal.esign",
            priority=30,
        ),
    )
    req.decision_id = res.decision_id
    return req


@executor(SEND_FOR_SIGNATURE.key)
async def _send(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        req = await session.get(SignatureRequest, uuid.UUID(ctx.payload["request_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        if req is None or business is None:
            raise NotFound("Request not found")
        if req.status != "draft":
            return ExecutionResult(data={"request_id": str(req.id), "already": req.status})
        c = await session.get(Contract, req.contract_id)
        assert c is not None
        if sha256(c.body) != req.document_sha256:
            req.status = "void"
            raise Conflict("The contract changed after it was prepared; prepare it again")
        for s in (await session.execute(select(Signer).where(Signer.request_id == req.id))).scalars():
            text = (
                f"Hello {s.name},\n\n{business.name} has sent you “{c.title}” to sign.\n\n"
                f"Read and sign it here: {sign_url(ctx.services, ctx.business_id, s.id)}\n\n"
                f"Document fingerprint (SHA-256): {req.document_sha256}\n"
            )
            await queue_email(
                session,
                to=s.email,
                subject=f"Please sign: {c.title}",
                text=text,
                html=text.replace("\n", "<br>"),
                business_id=business.id,
            )
        req.status = "sent"
        await _emit(session, business.id, "legal.signature.sent", "contract", c.id, "sent")
        return ExecutionResult(data={"request_id": str(req.id)}, summary=f"Sent “{c.title}” for signature.")


async def signing_page(services: Services, token: str) -> dict[str, Any]:
    ids = signer_ids(services, token)
    if ids is None:
        raise NotFound("Link not found")
    async with services.db.tenant(ids[0]) as session:
        s = await session.get(Signer, ids[1])
        req = await session.get(SignatureRequest, s.request_id) if s else None
        c = await session.get(Contract, req.contract_id) if req else None
        business = await session.get(Business, ids[0])
        if s is None or req is None or c is None or business is None or req.status not in ("sent", "completed"):
            raise NotFound("Link not found")
        return {
            "from": business.name,
            "title": c.title,
            "body": c.body,
            "sha256": req.document_sha256,
            "signer": s.name,
            "signed": s.signed_at is not None,
        }


async def sign(
    services: Services, token: str, *, typed_name: str, agree: bool, sha: str, ip: str | None
) -> dict[str, Any]:
    from projectx.modules.legal.service import mark_signed

    if not agree:
        raise ValidationFailed("Tick that you agree to sign electronically")
    ids = signer_ids(services, token)
    if ids is None:
        raise NotFound("Link not found")
    business_id, signer_id = ids
    async with services.db.tenant(business_id) as session:
        s = await session.get(Signer, signer_id, with_for_update=True)
        req = await session.get(SignatureRequest, s.request_id, with_for_update=True) if s else None
        if s is None or req is None or req.status != "sent":
            raise NotFound("Link not found")
        c = await session.get(Contract, req.contract_id, with_for_update=True)
        business = await session.get(Business, business_id)
        assert c is not None
        assert business is not None
        if sha != req.document_sha256 or sha256(c.body) != req.document_sha256:
            raise Conflict("The document changed; ask for a new link")
        if _norm(typed_name) != _norm(s.name):
            raise ValidationFailed("Type your name as it appears above")
        if s.signed_at is None:
            s.signed_name, s.signed_at, s.signed_ip, s.signed_sha256 = typed_name[:200], utcnow(), (ip or "")[:64], sha
            await _emit(session, business_id, "legal.signature.signed", "signature_request", req.id, "signed")
        left = await session.scalar(
            select(func.count()).select_from(Signer).where(Signer.request_id == req.id, Signer.signed_at.is_(None))
        )
        if not left:
            req.status, req.completed_at = "completed", utcnow()
            await _emit(session, business_id, "legal.signature.completed", "contract", c.id, "completed")
            if c.status == "draft":
                await mark_signed(session, business, c)
        return {"signed": True, "everyone_signed": not left}


async def audit_trail(session: AsyncSession, contract_id: uuid.UUID) -> list[dict[str, Any]]:
    out = []
    for req in (
        await session.execute(
            select(SignatureRequest)
            .where(SignatureRequest.contract_id == contract_id)
            .order_by(SignatureRequest.created_at.desc())
        )
    ).scalars():
        signers = (
            await session.execute(select(Signer).where(Signer.request_id == req.id).order_by(Signer.created_at))
        ).scalars()
        out.append(
            {
                "request_id": str(req.id),
                "status": req.status,
                "sha256": req.document_sha256,
                "provider": req.provider,
                "decision_id": str(req.decision_id) if req.decision_id else None,
                "created_at": req.created_at.isoformat() if req.created_at else None,
                "completed_at": req.completed_at.isoformat() if req.completed_at else None,
                "signers": [
                    {
                        "name": s.name,
                        "email": s.email,
                        "signed_name": s.signed_name,
                        "signed_at": s.signed_at.isoformat() if s.signed_at else None,
                        "ip": s.signed_ip,
                    }
                    for s in signers
                ],
            }
        )
    return out


# ---------------------------------------------------------------- trademarks and IP


async def ip_daily(session: AsyncSession, business: Business, today: date) -> int:
    n = 0
    due = (
        await session.execute(
            select(IpAsset)
            .where(
                IpAsset.status.in_(("filed", "registered")),
                IpAsset.renewal_due.is_not(None),
                IpAsset.renewal_due <= today + timedelta(days=IP_LEAD_DAYS),
                IpAsset.renewal_decision_id.is_(None),
            )
            .with_for_update()
        )
    ).scalars()
    for a in due:
        assert a.renewal_due is not None
        res = await decisions.propose(
            session,
            business.id,
            decisions.Proposal(
                action_type=RENEW_IP.key,
                title=f"Renew {a.kind} “{a.name}” ({a.jurisdiction or 'all'}) by {a.renewal_due:%d %b %Y}",
                summary=f"Number {a.number}. Classes: {', '.join(map(str, a.classes)) or 'n/a'}."[:300],
                payload={"ip_id": str(a.id)},
                why_now=f"Due {a.renewal_due:%d %b %Y}.",
                if_no="A lapsed mark or patent can be lost for good.",
                subject=("ip_asset", a.id),
                requested_by="pack:legal.ip",
                priority=20,
            ),
        )
        a.renewal_decision_id = res.decision_id
        await _emit(session, business.id, "legal.ip.renewal_due", "ip_asset", a.id, "due")
        n += 1
    lapsed = (
        await session.execute(
            select(IpAsset).where(IpAsset.status != "lapsed", IpAsset.renewal_due < today).with_for_update()
        )
    ).scalars()
    for a in lapsed:
        a.status = "lapsed"
    return n


async def ip_renewed(services: Services, business_id: uuid.UUID, decision: Any) -> None:
    async with services.db.tenant(business_id) as session:
        a = await session.get(IpAsset, uuid.UUID(decision.payload["ip_id"]), with_for_update=True)
        if a is None:
            return
        new = (decision.result or {}).get("new_renewal_due")
        a.renewal_due = (
            date.fromisoformat(str(new)) if new else (a.renewal_due or today_in("UTC")) + timedelta(days=3650)
        )
        a.renewal_decision_id, a.status = None, "registered"
        await _emit(session, business_id, "legal.ip.renewed", "ip_asset", a.id, "renewed")


# ---------------------------------------------------------------- privacy and policies


async def processors(services: Services, session: AsyncSession, business_id: uuid.UUID) -> list[str]:
    """The outside tools this business has connected: its sub-processors."""
    from projectx.spine.apps.models import AppConnection
    from projectx.spine.integrations.models import Integration

    names = {
        str(i.tool) for i in (await session.execute(select(Integration).where(Integration.mode != "off"))).scalars()
    }
    names |= {
        str(a.app)
        for a in (await session.execute(select(AppConnection).where(AppConnection.status == "connected"))).scalars()
    }
    return sorted(names)


def write_policy(kind: str, business: Business, tools: list[str], contact_email: str) -> str:
    country = business.country or "your country"
    if kind == "privacy":
        return (
            f"Privacy policy for {business.name}\n\n"
            f"Who we are. {business.name} ({business.website or 'our website'}). Questions: {contact_email}.\n\n"
            "What we collect. Your name and contact details when you get in touch or buy from us; what you buy and "
            "pay; messages you send us; and basic usage of our site and product.\n\n"
            "Why. To provide what you asked for, to bill you, to answer you, and to improve what we offer. We rely on "
            "our contract with you, our legitimate interests, and your consent where the law asks for it.\n\n"
            "Who we share it with. Only the services that help us run the business"
            + (f": {', '.join(tools)}" if tools else "")
            + ". We never sell personal data.\n\n"
            "How long. As long as we need it for these reasons and as the law requires (for example, tax records).\n\n"
            "Your rights. You can ask to see, correct, export or erase your data at any time by writing to "
            f"{contact_email}; "
            f"we answer within 30 days. You can also complain to the data protection authority in {country}.\n"
        )
    if kind == "terms":
        return (
            f"Terms of service for {business.name}\n\n"
            "Using our service. Use it lawfully and don't try to break or misuse it.\n\n"
            "Paying. Prices are as shown when you buy; invoices are due on the date they show.\n\n"
            "Your content stays yours; you let us use it only to provide the service.\n\n"
            "Liability. We do our best but can't promise the service will never fail; our liability is limited to what "
            "you paid us in the last twelve months, as far as the law allows.\n\n"
            f"These terms are governed by the laws of {country}. Questions: {contact_email}.\n"
        )
    if kind == "cookies":
        return (
            f"Cookie notice for {business.name}\n\n"
            "We use cookies that are needed for the site to work, and, only if you agree, cookies that help us "
            "understand how the site is used. You can change your choice at any time.\n"
        )
    raise ValidationFailed("Policies are privacy, terms or cookies")


def policy_contact(business: Business) -> str | None:
    """The address a written policy tells people to write to, if the business has given one."""
    settings = business.settings or {}
    known = (settings.get("legal") or {}).get("privacy_email") or settings.get("reply_to_email")
    if known:
        return str(known)
    return f"privacy@{business.website.split('//')[-1].strip('/')}" if business.website else None


async def draft_policy(
    services: Services, session: AsyncSession, business: Business, kind: str, contact_email: str | None = None
) -> str:
    """The policy as it would be written from the business's own facts. Nothing is saved or published."""
    contact = contact_email or policy_contact(business) or "privacy@example.com"
    return write_policy(kind, business, await processors(services, session, business.id), contact)


async def publish_policy(
    services: Services, session: AsyncSession, business: Business, kind: str, body: str | None
) -> PolicyDoc:
    text = body or await draft_policy(services, session, business, kind)
    last = await session.scalar(select(func.max(PolicyDoc.version)).where(PolicyDoc.kind == kind)) or 0
    doc = PolicyDoc(business_id=business.id, kind=kind, version=int(last) + 1, body=text, published_at=utcnow())
    session.add(doc)
    await session.flush()
    await _emit(session, business.id, "legal.policy.published", "policy_doc", doc.id, f"{kind} v{doc.version}")
    return doc


async def public_policy(services: Services, slug: str, kind: str) -> dict[str, Any]:
    async with services.db.session() as session:
        bid = await session.scalar(select(Business.id).where(Business.slug == slug))
    if bid is None:
        raise NotFound("Not found")
    async with services.db.tenant(bid) as session:
        doc = await session.scalar(
            select(PolicyDoc).where(PolicyDoc.kind == kind).order_by(PolicyDoc.version.desc()).limit(1)
        )
        if doc is None:
            raise NotFound("Not published")
        return {
            "kind": kind,
            "version": doc.version,
            "published_at": doc.published_at.isoformat() if doc.published_at else None,
            "body": doc.body,
        }


async def daily(services: Services, business_id: uuid.UUID) -> None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is not None:
            await ip_daily(session, business, today_in(business.timezone))
