"""What a map is: one document, with own kinds, their details and actions, links, and own details on built-in things.

Each part has an `id` that never changes, words people read (which can change any time), and a `key`: the name records
are kept under and programs use. The key is made from the words and follows them until the part is first published;
from then on it is fixed. `settle` does that, and puts back, as hidden, anything published that a new document
leaves out.
"""

from __future__ import annotations

import re
import secrets
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from functools import cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from projectx.kernel.errors import ValidationFailed
from projectx.spine.tenancy.areas import AREAS
from projectx.spine.tenancy.service import role_at_least

OWN = "own_"  # what every own kind's key starts with, so it can never be a built-in one's

MOST_KINDS = 60
MOST_DETAILS = 60
MOST_CHOICES = 50
MOST_LINKS = 150
MOST_ACTIONS = 20

DetailType = Literal[
    "text", "long_text", "number", "money", "date", "datetime", "yes_no", "choice", "email", "phone", "link", "member"
]
TYPE_WORDS: dict[str, str] = {
    "text": "a line of text",
    "long_text": "longer text",
    "number": "a number",
    "money": "an amount of money",
    "date": "a date",
    "datetime": "a date and time",
    "yes_no": "yes or no",
    "choice": "a choice from a list",
    "email": "an email address",
    "phone": "a phone number",
    "link": "a web link",
    "member": "someone on the team",
}
PERSONAL = ("email", "phone")  # always about a person, whoever set the detail up


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(default="", max_length=20, pattern=r"^[A-Za-z0-9_-]*$")
    key: str = Field(default="", max_length=80, pattern=r"^[A-Za-z0-9_]*$")
    title: str = Field(min_length=1, max_length=60)
    hidden: bool = False


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    key: str = Field(default="", max_length=60, pattern=r"^[A-Za-z0-9_]*$")
    title: str = Field(min_length=1, max_length=60)
    hidden: bool = False


class Detail(Part):
    hint: str = Field(default="", max_length=200)
    type: DetailType = "text"
    choices: list[Choice] = Field(default_factory=list)
    required: bool = False
    unique: bool = False
    private: bool = False  # for the owner and admins only
    personal: bool = False  # about a person: cleared when that person asks to be forgotten
    stands: bool = False  # "where it stands": the choice a board is made of


class Set_(BaseModel):
    """What an action does to one detail."""

    model_config = ConfigDict(extra="forbid")

    detail: str = Field(max_length=80)
    how: Literal["value", "ask", "today", "now", "me", "empty"] = "value"
    value: Any = None


class Add(BaseModel):
    """A linked thing an action also makes: a hearing for this case."""

    model_config = ConfigDict(extra="forbid")

    link: str = Field(max_length=80)  # the link from the new thing to this one
    sets: list[Set_] = Field(default_factory=list, max_length=20)


class Action(Part):
    what: str = Field(default="", max_length=200)
    who: Literal["anyone", "admin", "owner"] = "anyone"
    yes: bool = False  # needs a person's yes first
    when: list[str] = Field(default_factory=list, max_length=MOST_CHOICES)  # only while it stands at one of these
    sets: list[Set_] = Field(default_factory=list, max_length=20)
    adds: Add | None = None


class Kind(Part):
    many: str = Field(default="", max_length=60)  # what several are called: "Cases"
    what: str = Field(default="", max_length=200)
    department: str = Field(default="ops", max_length=20)
    name_label: str = Field(default="Name", max_length=60)  # what its name is called: "Case name"
    person: bool = False  # its name is a person's name
    private: bool = False
    details: list[Detail] = Field(default_factory=list)
    actions: list[Action] = Field(default_factory=list)

    @property
    def stands(self) -> Detail | None:
        return next((d for d in self.details if d.stands and d.type == "choice"), None)

    def detail(self, key: str) -> Detail | None:
        return next((d for d in self.details if d.key == key), None)


class Link(Part):
    """`title` is how the thing says it ("Client"), `back` how the other end does ("Cases")."""

    back: str = Field(min_length=1, max_length=60)
    back_key: str = Field(default="", max_length=80, pattern=r"^[A-Za-z0-9_]*$")
    of: str = Field(max_length=60)  # an own kind
    to: str = Field(max_length=60)  # an own kind or a built-in one
    many: bool = False  # can point at several
    required: bool = False
    private: bool = False


class Extra(BaseModel):
    """Own details on a built-in kind."""

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(max_length=60)
    details: list[Detail] = Field(default_factory=list)

    def detail(self, key: str) -> Detail | None:
        return next((d for d in self.details if d.key == key), None)


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kinds: list[Kind] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)
    extras: list[Extra] = Field(default_factory=list)
    shown: list[str] = Field(default_factory=list, max_length=120)  # built-in kinds brought onto the picture

    def kind(self, key: str) -> Kind | None:
        return next((k for k in self.kinds if k.key == key), None)

    def link(self, key: str) -> Link | None:
        return next((x for x in self.links if x.key == key), None)

    def added_to(self, kind: str) -> Extra | None:
        return next((e for e in self.extras if e.kind == kind), None)

    def details_of(self, kind: str) -> list[Detail]:
        own = self.kind(kind)
        if own is not None:
            return own.details
        extra = self.added_to(kind)
        return extra.details if extra is not None else []

    def out_of(self, kind: str) -> list[Link]:
        return [x for x in self.links if x.of == kind]

    def into(self, kind: str) -> list[Link]:
        return [x for x in self.links if x.to == kind]

    @property
    def empty(self) -> bool:
        return not (self.kinds or self.links or self.extras)


def read(raw: Any) -> Shape:
    """A document somebody sent. What is wrong with it is said in words."""
    try:
        return Shape.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        names = {"title": "Every part needs a name", "back": "Say what the other end calls this link"}
        field = next((str(p) for p in reversed(first["loc"]) if isinstance(p, str)), "")
        if first["type"] in ("string_too_short", "missing") and field in names:
            raise ValidationFailed(f"{names[field]}.") from exc
        if first["type"] == "string_too_long":
            most = (first.get("ctx") or {}).get("max_length")
            raise ValidationFailed(f"That is too long: {most} characters at most.") from exc
        raise ValidationFailed("This map could not be read. Reload the page and try again.") from exc


# ---------------------------------------------------------------- names


def _words(title: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+", plain.lower())


def camel(title: str) -> str:
    first, *rest = _words(title) or ["detail"]
    name = first + "".join(w.capitalize() for w in rest)
    return name if name[0].isalpha() else f"n{name}"


def snake(title: str) -> str:
    return "_".join(_words(title)) or "thing"


def detail_key(title: str) -> str:
    """An amount is two names for a program, `worthMinor` and `worthCurrency`, so no detail's own name ends like one."""
    name = camel(title)
    return f"{name}Detail" if re.search(r"[a-z0-9](Minor|Currency)$", name) else name


LONGEST = 46  # characters of a key: it also names the record in the ledger and on cards


def _free(wanted: str, taken: Iterable[str], join: str = "") -> str:
    held = set(taken)
    name, n = wanted[:LONGEST].rstrip("_"), 2
    while name in held:
        name, n = f"{wanted[: LONGEST - 4]}{join}{n}", n + 1
    return name


# Names a program couldn't use for a type of its own.
_RESERVED = {
    "Object",
    "Array",
    "Map",
    "Set",
    "String",
    "Number",
    "Boolean",
    "Date",
    "Error",
    "Function",
    "Symbol",
    "Promise",
}


def type_name(key: str) -> str:
    """What a program calls an own kind: `own_court_case` is `CourtCase`. One that is taken says it is own."""
    name = "".join(w.capitalize() for w in key.removeprefix(OWN).split("_") if w)
    if not name[:1].isalpha():
        name = f"Own{name}"
    return f"Own{name}" if name in _RESERVED or name in _built_in_names() else name


@cache
def _built_in_names() -> frozenset[str]:
    from projectx.spine.ontology.schema import all_types

    return frozenset(all_types())


@cache
def built_in() -> dict[str, Any]:
    """The built-in kinds something can be linked to or given own details: those kept in one table and named by an id.
    Kind -> the type a program sees, which also says whose department it is."""
    from projectx.spine.ontology.schema import all_types

    return {t.kind.kind: t for t in all_types().values() if len(t.kind.models) == 1 and t.uuid_key}


# What our screens call the built-in things whose own word is trade talk (`web/src/hubs/business/words.ts`), for the
# sentences written here.
SAID = {
    "client": "Customer",
    "project": "Job",
    "ticket": "Customer question",
    "expense": "Bill or expense",
    "vendor": "Supplier",
    "obligation": "Promise in a contract",
    "content": "Piece of content",
}


def title_of(shape: Shape, kind: str) -> str:
    own = shape.kind(kind)
    if own is not None:
        return own.title
    if kind in SAID:
        return SAID[kind]
    found = built_in().get(kind)
    return found.title if found is not None else kind.replace("_", " ").capitalize()


# ---------------------------------------------------------------- a new document, made whole

_OWN_NAMES = ("id", "name", "createdAt", "updatedAt")  # every own thing has these already


def _ids(parts: Sequence[Part]) -> None:
    """Every part has an id of its own, also when a document says the same one twice."""
    held: set[str] = set()
    for p in parts:
        if not p.id or p.id in held:
            p.id, p.key = secrets.token_hex(5), ""
        held.add(p.id)


def _keys(
    parts: Sequence[Part], live: dict[str, str], make: Callable[[str], str], taken: Iterable[str], join: str
) -> dict[str, str]:
    """Give every part its key. Returns old key -> new key, for what points at them inside the same document."""
    held = {*taken, *(live[p.id] for p in parts if p.id in live)}
    moved: dict[str, str] = {}
    for p in parts:
        before = p.key
        if p.id in live:
            p.key = live[p.id]
        else:
            p.key = _free(make(p.title), held, join)
            held.add(p.key)
        if before:
            moved[before] = p.key
    return moved


def _choices(d: Detail, old: Detail | None) -> None:
    if d.type != "choice":
        d.choices, d.stands = [], False
        return
    held = {c.key for c in old.choices} if old is not None else set()
    taken = {c.key for c in d.choices if c.key in held}
    seen: set[str] = set()
    for c in d.choices:
        if not c.key or c.key in seen:
            c.key = _free(snake(c.title), taken | seen, "_")
        seen.add(c.key)
    for c in old.choices if old is not None else []:
        if c.key not in seen:  # something may be standing there: kept, and no longer offered
            d.choices.append(c.model_copy(update={"hidden": True}))


def _details(details: list[Detail], old: list[Detail], taken: Iterable[str]) -> dict[str, str]:
    _ids(details)
    before = {d.id: d for d in old}
    moved = _keys(details, {d.id: d.key for d in old}, detail_key, taken, "")
    for d in details:
        _choices(d, before.get(d.id) if before.get(d.id) and before[d.id].type == "choice" else None)
        d.personal = d.personal or d.type in PERSONAL
    held = {d.id for d in details}
    details += [d.model_copy(deep=True, update={"hidden": True, "stands": False}) for d in old if d.id not in held]
    return moved


def settle(new: Shape, live: Shape | None) -> Shape:
    """The document as it is kept: keys given, what was published and left out put back as hidden, and checked."""
    out = new.model_copy(deep=True)
    old = live or Shape()
    old_kinds = {k.id: k for k in old.kinds}
    _ids(out.kinds)
    for k in out.kinds:
        k.many = k.many or _plural(k.title)
    kinds = _keys(out.kinds, {k.id: k.key for k in old.kinds}, lambda t: OWN + snake(t), (), "_")
    for k in out.kinds:
        before = old_kinds.get(k.id)
        moved = _details(k.details, before.details if before else [], _OWN_NAMES)
        _ids(k.actions)
        old_actions = before.actions if before else []
        _keys(k.actions, {a.id: a.key for a in old_actions}, camel, (), "")
        for a in k.actions:
            for s in a.sets:
                s.detail = moved.get(s.detail, s.detail)
        held = {a.id for a in k.actions}
        k.actions += [a.model_copy(deep=True, update={"hidden": True}) for a in old_actions if a.id not in held]
    held = {k.id for k in out.kinds}
    out.kinds += [k.model_copy(deep=True, update={"hidden": True}) for k in old.kinds if k.id not in held]

    details_moved = {}
    for e in out.extras:
        known = built_in().get(e.kind)
        taken = {*known.properties, *known.links} if known is not None else set()
        before_extra = old.added_to(e.kind)
        details_moved[e.kind] = _details(e.details, before_extra.details if before_extra else [], taken)
    held = {e.kind for e in out.extras}
    out.extras += [
        e.model_copy(update={"details": [d.model_copy(deep=True, update={"hidden": True}) for d in e.details]})
        for e in old.extras
        if e.kind not in held
    ]
    out.extras = [e for e in out.extras if e.details]

    _ids(out.links)
    for x in out.links:
        x.of, x.to = kinds.get(x.of, x.of), kinds.get(x.to, x.to)
    there = {k.key for k in out.kinds} | set(built_in())
    published = {x.id for x in old.links}
    out.links = [x for x in out.links if x.id in published or (x.of in there and x.to in there)]  # an end that went
    links = _link_keys(out, old)
    held = {x.id for x in out.links}
    out.links += [x.model_copy(update={"hidden": True}) for x in old.links if x.id not in held]
    for k in out.kinds:
        for a in k.actions:
            if a.adds is not None:
                a.adds.link = links.get(a.adds.link, a.adds.link)
    out.shown = list(dict.fromkeys(s for s in out.shown if s in built_in()))
    _check(out)
    return out


def _link_keys(out: Shape, old: Shape) -> dict[str, str]:
    """A link's key is one name in the whole map; what each end calls it only has to be free on that end."""
    fixed = {x.id: x for x in old.links}
    taken = {x.key for x in old.links}
    moved: dict[str, str] = {}
    for x in out.links:
        before = x.key
        if x.id in fixed:
            x.key, x.back_key = fixed[x.id].key, fixed[x.id].back_key
        else:
            # `decisions` leads from every thing to what was asked about it
            there = {"decisions", *(y.back_key for y in out.links if y.to == x.of and y.id in fixed)}
            title = x.title if camel(x.title) not in there else f"{x.title} link"
            x.key = _free(f"{x.of.removeprefix(OWN)}_{snake(title)}", taken, "_")
            taken.add(x.key)
            x.back_key = ""
        if before:
            moved[before] = x.key
    for x in out.links:
        if not x.back_key:
            known = built_in().get(x.to)
            on_end = {y.back_key for y in out.links if y.to == x.to and y.back_key}
            on_end |= {out_name(y) for y in out.links if y.of == x.to}
            on_end |= {*known.links, *known.properties} if known is not None else {"decisions"}
            x.back_key = _free(camel(x.back), on_end)
    return moved


def out_name(x: Link) -> str:
    """What a program calls the link from the thing it starts on: `case_client` on a case is `client`."""
    return camel(x.key.removeprefix(x.of.removeprefix(OWN)).replace("_", " "))


def _plural(title: str) -> str:
    from projectx.spine.ontology.names import plural

    *first, last = title.split(" ")
    try:
        many = plural(last)
    except IndexError:
        return title
    return " ".join([*first, many.lower() if last.islower() else many])


# ---------------------------------------------------------------- is it whole


def _twice(names: Iterable[str]) -> str | None:
    seen: set[str] = set()
    for n in names:
        if n.lower() in seen:
            return n
        seen.add(n.lower())
    return None


def _check(s: Shape) -> None:
    kinds = [k for k in s.kinds if not k.hidden]
    if len(kinds) > MOST_KINDS or len(s.kinds) > 2 * MOST_KINDS:
        raise ValidationFailed(f"A map can hold {MOST_KINDS} kinds of its own.")
    if len([x for x in s.links if not x.hidden]) > MOST_LINKS:
        raise ValidationFailed(f"A map can hold {MOST_LINKS} links of its own.")
    if again := _twice(k.title for k in kinds):
        raise ValidationFailed(f"There are two kinds called “{again}”. Give one another name.")
    for k in kinds:
        if k.department not in AREAS:
            raise ValidationFailed(f"“{k.title}” needs a department.")
        _check_details(k.title, k.details)
        if sum(d.stands for d in k.details if not d.hidden) > 1:
            raise ValidationFailed(f"“{k.title}” can have only one detail that says where it stands.")
        _check_actions(s, k)
    for e in s.extras:
        if e.kind not in built_in():
            raise ValidationFailed("Own details can't be added to that kind of thing.")
        _check_details(title_of(s, e.kind), e.details)
    for x in s.links:
        if x.hidden:
            continue
        of = s.kind(x.of)
        if of is None:
            raise ValidationFailed(f"The link “{x.title}” starts at something that isn't on the map.")
        if s.kind(x.to) is None and x.to not in built_in():
            raise ValidationFailed(f"The link “{x.title}” leads to something that isn't on the map.")
    for k in kinds:
        if again := _twice(x.title for x in s.links if x.of == k.key and not x.hidden):
            raise ValidationFailed(f"“{k.title}” has two links called “{again}”. Give one another name.")


def _check_details(of: str, details: list[Detail]) -> None:
    shown = [d for d in details if not d.hidden]
    if len(shown) > MOST_DETAILS:
        raise ValidationFailed(f"“{of}” can have {MOST_DETAILS} details.")
    if again := _twice(d.title for d in shown):
        raise ValidationFailed(f"“{of}” has two details called “{again}”. Give one another name.")
    for d in shown:
        if d.type != "choice":
            continue
        offered = [c for c in d.choices if not c.hidden]
        if len(offered) < 2:
            raise ValidationFailed(
                f"“{d.title}” on “{of}” is a choice, so it needs at least two things to choose from."
            )
        if len(offered) > MOST_CHOICES:
            raise ValidationFailed(f"“{d.title}” can have {MOST_CHOICES} choices.")
        if again := _twice(c.title for c in offered):
            raise ValidationFailed(f"“{d.title}” has the choice “{again}” twice.")


def _check_sets(s: Shape, a: Action, of: Kind, sets: list[Set_]) -> None:
    from projectx.spine.map.values import clean

    seen: set[str] = set()
    for x in sets:
        d = of.detail(x.detail)
        if d is None or d.hidden:
            raise ValidationFailed(f"The action “{a.title}” changes a detail that “{of.title}” doesn't have.")
        if x.detail in seen:
            raise ValidationFailed(f"The action “{a.title}” changes “{d.title}” twice.")
        seen.add(x.detail)
        if (d.private or of.private) and a.who == "anyone":
            raise ValidationFailed(
                f"“{d.title}” is for the owner and admins only, so the action “{a.title}” has to be too."
            )
        fits = {"today": ("date",), "now": ("datetime",), "me": ("member",)}.get(x.how)
        if fits is not None and d.type not in fits:
            raise ValidationFailed(f"“{d.title}” is {TYPE_WORDS[d.type]}, so “{a.title}” can't fill it in that way.")
        if x.how == "value":
            x.value = clean(d, x.value)
            if x.value is None:
                raise ValidationFailed(f"Say what “{a.title}” sets “{d.title}” to.")
        else:
            x.value = None


def _check_actions(s: Shape, k: Kind) -> None:
    shown = [a for a in k.actions if not a.hidden]
    if len(shown) > MOST_ACTIONS:
        raise ValidationFailed(f"“{k.title}” can have {MOST_ACTIONS} actions of its own.")
    if again := _twice(a.title for a in shown):
        raise ValidationFailed(f"“{k.title}” has two actions called “{again}”. Give one another name.")
    for a in shown:
        if k.private and a.who == "anyone":
            a.who = "admin"
        if not a.sets and a.adds is None:
            raise ValidationFailed(f"The action “{a.title}” doesn't do anything yet. Say which detail it changes.")
        _check_sets(s, a, k, a.sets)
        if a.when:
            stands = k.stands
            offered = {c.key for c in stands.choices} if stands is not None else set()
            if not set(a.when) <= offered:
                raise ValidationFailed(f"The action “{a.title}” waits for a state that “{k.title}” doesn't have.")
        if a.adds is not None:
            link = s.link(a.adds.link)
            other = s.kind(link.of) if link is not None and not link.hidden and link.to == k.key else None
            if other is None or other.hidden:
                raise ValidationFailed(f"The action “{a.title}” adds something that isn't linked to “{k.title}”.")
            _check_sets(s, a, other, a.adds.sets)


# ---------------------------------------------------------------- what one person sees of it


def sees_built_in(kind: str, role: str, areas: Sequence[str] | None) -> bool:
    from projectx.spine.ontology.schema import _seen

    found = built_in().get(kind)
    return found is not None and found.name in _seen(role_at_least(role, "admin"), tuple(areas or ()))


def seen_by(shape: Shape, role: str, areas: Sequence[str] | None = None) -> Shape:
    """The map without what is hidden and without what this person may not see. Everything that reads or writes a record
    starts from this, so the rest reads the same as something that doesn't exist."""
    admin = role_at_least(role, "admin")
    # Somebody who may only look sees that an action is there; doing it is refused, as with every other button
    ranks = {"anyone": "viewer", "admin": "admin", "owner": "owner"}

    def details(of: list[Detail]) -> list[Detail]:
        return [d for d in of if not d.hidden and (admin or not d.private)]

    kinds = [
        k.model_copy(
            update={
                "details": details(k.details),
                "actions": [a for a in k.actions if not a.hidden and role_at_least(role, ranks[a.who])],
            }
        )
        for k in shape.kinds
        if not k.hidden and (not areas or k.department in areas) and (admin or not k.private)
    ]
    own = {k.key for k in kinds}
    links = [
        x
        for x in shape.links
        if not x.hidden
        and (admin or not x.private)
        and x.of in own
        and (x.to in own or (not x.to.startswith(OWN) and sees_built_in(x.to, role, areas)))
    ]
    keys = {x.key for x in links}
    for k in kinds:
        k.actions = [a for a in k.actions if a.adds is None or a.adds.link in keys]
    extras = [
        e.model_copy(update={"details": found})
        for e in shape.extras
        if sees_built_in(e.kind, role, areas) and (found := details(e.details))
    ]
    return Shape(kinds=kinds, links=links, extras=extras, shown=shape.shown)
