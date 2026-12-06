"""The pack kit: what a partner writes, and the checks a pack must pass before anyone can install it.

A partner pack is a manifest, never code. Partners can't run code inside the platform; a pack reacts to events in
the ledger and proposes actions that already exist, so every proposal still goes through the policy engine, the
founder's levels and undo. The same rules as our own packs apply: a closed loop, a playbook of steps, a proof read
from the ledger, and tests that pass. Country packs add compliance rules for their country and name the local
professional who can take the work over.

Manifest (JSON):
    key           "<partner slug>.<name>", lowercase
    title, description, module (a department), loop (one of the loops)
    playbook      three or more steps
    tools         what it touches
    graded_by     the number it is judged on
    proofs        [{event, where}] outcome events that prove the loop closed
    triggers      [{event, where, propose: {action, title, payload, why_now}}]
                  title and payload values may use {field} from the event's data, nothing else
    country       ISO code, for country packs
    handshake     the desk professional kind for the takeover (tax | payroll | legal | accounting)
    compliance_rules  [{key, title, authority, area, kind, monthly_day | quarterly_offset_days | yearly}]
    tests         [{event, data, expect: action key or null}], at least one per trigger
"""

from __future__ import annotations

import re
import string
from typing import Any

from pydantic import BaseModel, Field, ValidationError

KEY = re.compile(r"^[a-z0-9-]{3,40}\.[a-z0-9_-]{3,60}$")
FIELD = re.compile(r"\{([a-z0-9_]+)\}")
PROFESSIONALS = ("tax", "payroll", "legal", "accounting")
FORBIDDEN_MODULES = ("spine",)  # partner packs work inside departments, never on the platform itself


class Where(BaseModel):
    event: str = Field(min_length=3, max_length=100)
    where: dict[str, str] = Field(default_factory=dict)


class Propose(BaseModel):
    action: str = Field(min_length=3, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    payload: dict[str, str] = Field(default_factory=dict)
    why_now: str = Field(default="", max_length=300)


class Trigger(Where):
    propose: Propose


class RuleIn(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9_]{3,40}$")
    title: str = Field(min_length=3, max_length=200)
    authority: str = Field(default="", max_length=200)
    area: str = Field(default="tax", pattern="^(tax|payroll|legal|admin)$")
    kind: str = Field(default="filing", pattern="^(filing|payment|year_end|registration)$")
    monthly_day: int | None = Field(default=None, ge=1, le=28)
    quarterly_offset_days: int | None = Field(default=None, ge=1, le=120)
    yearly: list[tuple[int, int]] = Field(default_factory=list, max_length=12)


class TestCase(BaseModel):
    event: str
    data: dict[str, Any] = Field(default_factory=dict)
    expect: str | None = None


class Manifest(BaseModel):
    key: str
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=4000)
    module: str
    loop: str
    playbook: list[str] = Field(min_length=3, max_length=12)
    tools: list[str] = Field(default_factory=list, max_length=20)
    graded_by: str = Field(min_length=3, max_length=200)
    proofs: list[Where] = Field(min_length=1, max_length=10)
    triggers: list[Trigger] = Field(default_factory=list, max_length=20)
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    handshake: str | None = None
    compliance_rules: list[RuleIn] = Field(default_factory=list, max_length=50)
    tests: list[TestCase] = Field(default_factory=list, max_length=100)


def render(template: str, data: dict[str, Any]) -> str:
    """Fill {field} from the event's data only; anything else stays as written."""
    return FIELD.sub(lambda m: str(data.get(m.group(1), "")), template)


def matches(where: dict[str, str], data: dict[str, Any]) -> bool:
    return all(str(data.get(k)) == v for k, v in where.items())


def fire(manifest: Manifest, event: str, data: dict[str, Any]) -> list[Trigger]:
    return [t for t in manifest.triggers if t.event == event and matches(t.where, data)]


def check(raw: dict[str, Any], *, partner_slug: str) -> dict[str, Any]:
    """Run every check the kit makes. Returns {ok, problems, tests, manifest}."""
    from projectx.spine.ledger.events import _REGISTRY as EVENTS
    from projectx.spine.modules import load_modules as modules
    from projectx.spine.packs.registry import LOOPS
    from projectx.spine.policy.actions import get_action
    from projectx.spine.policy.levels import Level

    try:
        m = Manifest.model_validate(raw)
    except ValidationError as exc:
        return {
            "ok": False,
            "problems": [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()],
            "tests": [],
            "manifest": None,
        }
    problems: list[str] = []
    if not KEY.match(m.key) or not m.key.startswith(f"{partner_slug}."):
        problems.append(f"key must look like “{partner_slug}.<name>” (lowercase)")
    if m.module in FORBIDDEN_MODULES or m.module not in {x.key for x in modules()}:
        problems.append(f"module “{m.module}” isn't a department packs can work in")
    if m.loop not in LOOPS:
        problems.append(f"loop “{m.loop}” is not one of {sorted(LOOPS)}")
    if any(len(step.split()) < 3 for step in m.playbook):
        problems.append("each playbook step should be a sentence, not a word")
    for p in m.proofs:
        if p.event not in EVENTS:
            problems.append(f"proof event “{p.event}” isn't a registered event")
    if not m.triggers and not m.compliance_rules:
        problems.append("a pack needs triggers or compliance rules: something it does")
    for t in m.triggers:
        if t.event not in EVENTS:
            problems.append(f"trigger event “{t.event}” isn't a registered event")
        action = get_action(t.propose.action)
        if action is None:
            problems.append(f"action “{t.propose.action}” doesn't exist")
        elif action.max_level == Level.NEVER:
            problems.append(f"action “{t.propose.action}” is never allowed")
        fields = {*FIELD.findall(t.propose.title), *(f for v in t.propose.payload.values() for f in FIELD.findall(v))}
        bad = [f for f in fields if f not in _fields(EVENTS.get(t.event))]
        if bad and t.event in EVENTS:
            problems.append(f"trigger on “{t.event}” uses fields the event doesn't carry: {', '.join(sorted(bad))}")
        if any(c in t.propose.title for c in "<>") or not _plain(t.propose.title):
            problems.append("titles are plain text")
    if m.country is not None and m.handshake not in PROFESSIONALS:
        problems.append(f"a country pack names its local professional: one of {', '.join(PROFESSIONALS)}")
    if m.handshake is not None and m.handshake not in PROFESSIONALS:
        problems.append(f"handshake must be one of {', '.join(PROFESSIONALS)}")
    if m.compliance_rules and m.country is None:
        problems.append("compliance rules belong to a country pack: set country")
    for r in m.compliance_rules:
        if sum(x is not None and x != [] for x in (r.monthly_day, r.quarterly_offset_days, r.yearly or None)) != 1:
            problems.append(f"rule “{r.key}” needs exactly one schedule: monthly_day, quarterly_offset_days or yearly")
    results = []
    covered: set[int] = set()
    if m.triggers and not m.tests:
        problems.append("add tests: at least one per trigger")
    for i, case in enumerate(m.tests):
        fired = fire(m, case.event, case.data)
        for t in fired:
            covered.add(m.triggers.index(t))
        got = fired[0].propose.action if fired else None
        passed = got == case.expect
        results.append({"case": i, "event": case.event, "expected": case.expect, "got": got, "passed": passed})
        if not passed:
            problems.append(f"test {i} expected {case.expect} but got {got}")
    missing = [i for i in range(len(m.triggers)) if i not in covered]
    if m.tests and missing:
        problems.append(f"triggers without a test that fires them: {missing}")
    return {"ok": not problems, "problems": problems, "tests": results, "manifest": m.model_dump(mode="json")}


def _fields(event_type: Any) -> set[str]:
    schema = getattr(event_type, "schema", None)
    return set(getattr(schema, "model_fields", {}) or {})


def _plain(text: str) -> bool:
    return all(c in string.printable or ord(c) > 127 for c in text)
