"""Ready-made pieces to start a map from. Each is added with one press and then changed to fit the company.

They are our own reasoning from reading about how service companies work, not checked with a real company yet. That is
why each is small, and why the screen calls them a starting point.
"""

from __future__ import annotations

from typing import Any

from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.spine.map.shape import Shape


def _d(title: str, type_: str = "text", **more: Any) -> dict[str, Any]:
    choices = more.pop("choices", None)
    return {
        "key": _key(title),
        "title": title,
        "type": type_,
        "choices": [{"key": _snake(c), "title": c} for c in choices or []],
        **more,
    }


def _snake(title: str) -> str:
    return "_".join("".join(c if c.isalnum() else " " for c in title.lower()).split())


def _key(title: str) -> str:
    first, *rest = _snake(title).split("_")
    return first + "".join(w.capitalize() for w in rest)


def _to(title: str, state: str, stands: str, **more: Any) -> dict[str, Any]:
    """An action that moves a thing on to another state."""
    return {
        "key": _key(title),
        "title": title,
        "sets": [{"detail": stands, "how": "value", "value": _snake(state)}, *more.pop("sets", [])],
        **more,
    }


def _kind(
    title: str, many: str, what: str, department: str, details: list[dict[str, Any]], **more: Any
) -> dict[str, Any]:
    return {
        "key": f"own_{_snake(title)}",
        "title": title,
        "many": many,
        "what": what,
        "department": department,
        "details": details,
        **more,
    }


def _link(of: str, title: str, back: str, to: str, **more: Any) -> dict[str, Any]:
    return {"key": f"{of}_{_snake(title)}", "title": title, "back": back, "of": f"own_{of}", "to": to, **more}


PIECES: dict[str, dict[str, Any]] = {
    "project_work": {
        "title": "Project work",
        "what": "For a studio or anyone who builds something: the brief, each piece of work and its versions, the "
        "client's rounds of comments, and the extras they ask for.",
        "kinds": [
            _kind(
                "Brief", "Briefs", "What the client asked for, in their words, and what is left out.", "ops",
                [
                    _d("State", "choice", choices=["Being written", "With the client", "Agreed"], stands=True),
                    _d("What they want", "long_text"),
                    _d("What is not included", "long_text", hint="Anything not listed here is not part of the price."),
                    _d("Rounds of changes included", "number"),
                    _d("Needed by", "date"),
                ],
                actions=[
                    _to("Send to the client", "With the client", "state", when=["being_written"]),
                    _to("Agree the brief", "Agreed", "state", when=["with_the_client", "being_written"], yes=True),
                ],
            ),
            _kind(
                "Piece of work", "Pieces of work", "One thing being made: a page, a design, an article.", "ops",
                [
                    _d(
                        "State", "choice", stands=True,
                        choices=["To do", "Being made", "Our own check", "With the client", "Approved"],
                    ),
                    _d("Version", "number", hint="Goes up each time it is changed after somebody has seen it."),
                    _d("Who makes it", "member"),
                    _d("Due", "date"),
                    _d("Where it is", "link"),
                    _d("Waiting for", "text", hint="Who or what it waits for, if it does."),
                    _d("Waiting since", "date"),
                ],
                actions=[
                    _to("Start", "Being made", "state", when=["to_do"]),
                    _to("Ready for our check", "Our own check", "state", when=["being_made"]),
                    _to("Send to the client", "With the client", "state", when=["our_own_check"]),
                    _to("Client approved it", "Approved", "state", when=["with_the_client"]),
                ],
            ),
            _kind(
                "Review round", "Review rounds", "One round of the client's comments on a version.", "ops",
                [
                    _d("State", "choice", choices=["Waiting for comments", "Comments in", "Done"], stands=True),
                    _d("Version looked at", "number"),
                    _d("Asked on", "date"),
                    _d("Who approves", "text", hint="The person who can say yes, not only the one who sends comments."),
                    _d("Comments", "long_text"),
                ],
            ),
            _kind(
                "Extra request", "Extra requests", "Something the client asked for that isn't in the brief.", "ops",
                [
                    _d("State", "choice", choices=["Asked", "Charged", "Swapped", "A gift", "Said no"], stands=True),
                    _d("What it is", "long_text"),
                    _d("Worth", "money", hint="Also when it is a gift, so you see what was given away."),
                    _d("Asked on", "date"),
                    _d("Why", "text", hint="Why it was a gift, or what it was swapped for."),
                ],
                actions=[
                    _to("Charge for it", "Charged", "state", when=["asked"], sets=[{"detail": "worth", "how": "ask"}]),
                    _to("Swap it", "Swapped", "state", when=["asked"], sets=[{"detail": "why", "how": "ask"}]),
                    _to(
                        "Give it as a gift", "A gift", "state", when=["asked"], yes=True,
                        sets=[{"detail": "worth", "how": "ask"}, {"detail": "why", "how": "ask"}],
                    ),
                ],
            ),
        ],
        "links": [
            _link("brief", "Client", "Briefs", "client"),
            _link("brief", "Job", "Briefs", "project"),
            _link("piece_of_work", "Job", "Pieces of work", "project"),
            _link("piece_of_work", "Brief", "Pieces of work", "own_brief"),
            _link("review_round", "Piece of work", "Review rounds", "own_piece_of_work", required=True),
            _link("extra_request", "Client", "Extra requests", "client"),
            _link("extra_request", "Job", "Extra requests", "project"),
        ],
    },
    "monthly_work": {
        "title": "Monthly work",
        "what": "For anyone paid by the month: what was promised for it and what was delivered, and what a job was "
        "thought to take before it was priced.",
        "kinds": [
            _kind(
                "Monthly retainer", "Monthly retainers", "One client's month: what they get for the fee.", "ops",
                [
                    _d("State", "choice", choices=["Running", "Paused", "Ended"], stands=True),
                    _d("Fee a month", "money"),
                    _d("Promised a month", "number", hint="How many: posts, articles, hours."),
                    _d("Of what", "text"),
                    _d("Delivered this month", "number"),
                    _d("Carried over", "number"),
                    _d("Started on", "date"),
                    _d("Ends or renews on", "date"),
                ],
                actions=[
                    _to("Pause", "Paused", "state", when=["running"], yes=True),
                    _to("Start again", "Running", "state", when=["paused"]),
                ],
            ),
            _kind(
                "Estimate", "Estimates", "The hours a job was thought to take, before a price was put on it.", "ops",
                [
                    _d("Hours the makers said", "number"),
                    _d("Hours in the price", "number", hint="If this is lower, say why below."),
                    _d("Hours it really took", "number"),
                    _d("What it assumes", "long_text"),
                    _d("Why the hours were cut", "text"),
                ],
            ),
        ],
        "links": [
            _link("monthly_retainer", "Client", "Monthly retainers", "client", required=True),
            _link("estimate", "Deal", "Estimates", "deal"),
            _link("estimate", "Job", "Estimates", "project"),
        ],
    },
    "client_people": {
        "title": "Client people",
        "what": "Who is who at a client: who sends the work, who pays, who can say yes and who can stop it.",
        "kinds": [
            _kind(
                "Person at a client", "People at clients", "Somebody who works for a client, and their part.", "ops",
                [
                    _d(
                        "Part", "choice", choices=["Contact", "Pays", "Approves", "Can stop it"],
                        hint="The one who writes to you is often not the one who can say yes.",
                    ),
                    _d("Job title"),
                    _d("Email", "email", personal=True),
                    _d("Phone", "phone", personal=True),
                    _d("Still there", "yes_no"),
                    _d("Good to know", "text", personal=True),
                ],
                name_label="Their name",
                person=True,
            ),
        ],
        "links": [_link("person_at_a_client", "Client", "Their people", "client", required=True)],
    },
    "cases": {
        "title": "Cases",
        "what": "For a law firm: each case, its hearings and deadlines.",
        "kinds": [
            _kind(
                "Case", "Cases", "A matter you handle for a client.", "ops",
                [
                    _d("State", "choice", choices=["Open", "Waiting", "Closed"], stands=True),
                    _d("Case number", "text", unique=True),
                    _d("Court", "text"),
                    _d("Other side", "text", personal=True),
                    _d("Who leads it", "member"),
                    _d("Opened on", "date"),
                    _d("Closed on", "date"),
                    _d("How it ended", "long_text"),
                ],
                name_label="Case name",
                actions=[
                    _to(
                        "Close the case", "Closed", "state", when=["open", "waiting"], yes=True,
                        sets=[{"detail": "closedOn", "how": "today"}, {"detail": "howItEnded", "how": "ask"}],
                    ),
                    _to("Open it again", "Open", "state", when=["closed"], who="admin",
                        sets=[{"detail": "closedOn", "how": "empty"}]),
                    {
                        "key": "addAHearing",
                        "title": "Add a hearing",
                        "sets": [],
                        "adds": {"link": "hearing_case", "sets": [{"detail": "when", "how": "ask"}]},
                        "when": ["open", "waiting"],
                    },
                ],
            ),
            _kind(
                "Hearing", "Hearings", "A day in court, or before anyone who decides.", "ops",
                [
                    _d("When", "datetime"),
                    _d("Where", "text"),
                    _d("What for", "text"),
                    _d("What was decided", "long_text"),
                    _d("Next step by", "date"),
                ],
            ),
        ],
        "links": [
            _link("case", "Client", "Cases", "client", required=True),
            _link("hearing", "Case", "Hearings", "own_case", required=True),
        ],
    },
}  # fmt: skip


def listing(now: Shape) -> list[dict[str, Any]]:
    """The pieces, with what is in each and whether the map has it already."""
    have = {k.title.lower() for k in now.kinds if not k.hidden}
    return [
        {
            "key": key,
            "title": p["title"],
            "what": p["what"],
            "kinds": [k["title"] for k in p["kinds"]],
            "there": all(k["title"].lower() in have for k in p["kinds"]),
        }
        for key, p in PIECES.items()
    ]


def add(now: Shape, piece: str) -> Shape:
    """The map with one piece added. Kinds it has already by that name are left as they are."""
    p = PIECES.get(piece)
    if p is None:
        raise NotFound("There is no such piece.")
    have = {k.title.lower(): k.key for k in now.kinds if not k.hidden}
    fresh = [k for k in p["kinds"] if k["title"].lower() not in have]
    if not fresh:
        raise ValidationFailed(f"“{p['title']}” is on the map already.")
    same = {k["key"]: have[k["title"].lower()] for k in p["kinds"] if k["title"].lower() in have}
    new = {k["key"] for k in fresh}
    links = [
        {**x, "of": same.get(x["of"], x["of"]), "to": same.get(x["to"], x["to"])} for x in p["links"] if x["of"] in new
    ]
    raw = now.model_dump(mode="json")
    return Shape.model_validate({**raw, "kinds": [*raw["kinds"], *fresh], "links": [*raw["links"], *links]})
