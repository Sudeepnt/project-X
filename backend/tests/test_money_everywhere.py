"""Not every currency has a hundred parts: a yen has none, a dinar a thousand."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest

from projectx.kernel import money
from projectx.kernel.money import round_fifty_minor
from projectx.modules.strategy.engine import card, whatifs


def test_the_screens_and_the_server_agree_on_decimals() -> None:
    source = (Path(__file__).parents[2] / "web/src/lib/format.ts").read_text()
    for name, digits in (("ZERO", 0), ("THREE", 3)):
        listed = re.search(rf"const {name} = \[(.*?)\]", source, re.S)
        assert listed is not None
        assert set(re.findall(r'"(\w+)"', listed[1])) == {c for c, d in money._EXPONENTS.items() if d == digits}


@pytest.mark.parametrize(("currency", "minor"), [("USD", 5_000), ("INR", 500_000), ("JPY", 5_000), ("KWD", 20_000)])
def test_a_first_limit_is_about_fifty_dollars_in_any_currency(currency: str, minor: int) -> None:
    assert round_fifty_minor(currency) == minor


@pytest.mark.parametrize(("currency", "minor"), [("INR", 5_000_000), ("JPY", 50_000), ("KWD", 50_000_000)])
def test_a_question_in_words_counts_in_its_own_currency(currency: str, minor: int) -> None:
    read = whatifs.read_by_rules("What if we hire a designer at 50,000 a month?", date(2026, 12, 1), [], currency)
    assert next(iter(read["hire"]["people"]))["monthly_cost_minor"] == minor
    assert card.money(minor, currency) == f"{currency} 50,000"
