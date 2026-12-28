"""What a department is called when we write a sentence to a founder. Records keep the short key ("gtm")."""

from __future__ import annotations

NAMES = {
    "gtm": "Marketing and sales",
    "finance": "Money",
    "ops": "Work and support",
    "people": "People",
    "legal": "Contracts and legal",
    "compliance": "Tax and deadlines",
    "admin": "Office",
    "product": "Product and website",
    "strategy": "Strategy",
    "network": "Village",
    "spine": "The platform itself",
}


def department(key: str) -> str:
    """The plain name; a department nobody has named here yet is called by the title it registered with."""
    if key in NAMES:
        return NAMES[key]
    from projectx.spine.modules import modules

    return next((m.title for m in modules() if m.key == key), key.replace("_", " ").capitalize())


def count(n: int, one: str, many: str) -> str:
    """ "1 card", "3 cards"."""
    return f"{n:,} {one if n == 1 else many}"


def listed(names: list[str], most: int = 3) -> str:
    """Names in a sentence: "X, Instagram and LinkedIn", and past a few "X, Instagram and 3 more"."""
    names = list(dict.fromkeys(names))
    if len(names) > most:
        names = [*names[: most - 1], f"{len(names) - most + 1} more"]
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]])) if names else ""
