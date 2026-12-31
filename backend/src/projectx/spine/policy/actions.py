"""Registry of action types: everything an agent may ask to do, with its safety metadata.

An action that is not registered cannot run: the policy engine treats it as NEVER.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from projectx.kernel.errors import ValidationFailed
from projectx.spine.policy.levels import Level


@dataclass(frozen=True)
class Ask:
    """Something only the person who did a task can tell us (a filing's reference, a licence's new date).

    Screens draw the form from this, so a new kind of task needs no new screen.
    """

    key: str
    label: str
    kind: Literal["text", "date", "number"] = "text"
    when: str | None = None  # only asked when the task's payload has this set


@dataclass(frozen=True)
class ActionType:
    key: str
    module: str
    title: str
    description: str
    default_level: Level
    max_level: Level
    reversible: bool
    moves_money: bool = False
    pay: bool = False  # what people are paid, or as private as that: only the owner and admins see it and answer it
    public: bool = False
    undo: str | None = None
    pack: str | None = None
    promotable: bool = True
    own_login: bool = False  # done by hand while signed in as the business: nobody at Project X can do it for them
    theirs_only: bool = False  # Project X people asked for it, so none of them can be the one who says yes
    yes: str | None = None  # the words on the button that says yes, naming what happens ("Approve and send")
    asks: tuple[Ask, ...] = ()  # what to write down when a person marks it done; every answer is optional

    def __post_init__(self) -> None:
        if self.default_level > self.max_level:
            raise ValueError(f"{self.key}: default level is above the ceiling")
        if not self.reversible and self.max_level > Level.ASK_FIRST:
            raise ValueError(f"{self.key}: an irreversible action (one-way door) can never run without approval")
        if self.reversible and self.max_level >= Level.RUN_AND_TELL and not self.undo:
            raise ValueError(f"{self.key}: actions that may run alone must say how to undo them")

    @property
    def one_way_door(self) -> bool:
        return not self.reversible


_REGISTRY: dict[str, ActionType] = {}


def register_action(action: ActionType) -> ActionType:
    existing = _REGISTRY.get(action.key)
    if existing is not None and existing != action:
        raise ValueError(f"action {action.key!r} registered twice with different definitions")
    _REGISTRY[action.key] = action
    return action


def get_action(key: str) -> ActionType | None:
    return _REGISTRY.get(key)


def yes_words(action_type: str) -> str:
    """What the button that says yes reads: the thing that happens, where the action names it."""
    action = get_action(action_type)
    return (action.yes if action else None) or "Approve"


def asks_for(action_type: str, payload: Mapping[str, Any]) -> list[Ask]:
    action = _REGISTRY.get(action_type)
    return [a for a in action.asks if a.when is None or payload.get(a.when)] if action else []


def check_answers(action_type: str, payload: Mapping[str, Any], result: Mapping[str, Any] | None) -> dict[str, Any]:
    """Empty answers are dropped; a wrong one is refused here, while the person is still looking at the form."""
    kept = {k: v for k, v in (result or {}).items() if v not in (None, "")}
    for ask in asks_for(action_type, payload):
        if ask.key not in kept:
            continue
        try:
            if ask.kind == "date":
                date.fromisoformat(str(kept[ask.key]))
            elif ask.kind == "number" and int(kept[ask.key]) < 0:
                raise ValueError
        except (ValueError, TypeError) as exc:
            what = "a date" if ask.kind == "date" else "a whole number"
            raise ValidationFailed(f"{ask.label}: that is not {what}") from exc
    return kept


def all_actions() -> list[ActionType]:
    return sorted(_REGISTRY.values(), key=lambda a: a.key)
