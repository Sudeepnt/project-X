"""A person who opens an old or wrong link gets a page they can read; a program gets the same problem+json as ever."""

from __future__ import annotations

from typing import Any

import pytest

from projectx.spine.look import INK, PAPER, contrast, ink_on, is_plain, on_colour, reads_on

BROWSER = {"accept": "text/html,application/xhtml+xml,*/*;q=0.8"}


@pytest.mark.parametrize(
    "path", ["/p/nobody/nothing", "/l/nothing", "/u/wrong", "/c/wrong", "/public/nobody/dashboard"]
)
async def test_a_dead_link_is_a_page_for_a_person(client: Any, path: str) -> None:
    r = await client.get(path, headers=BROWSER)
    assert r.status_code in (400, 404)
    assert r.headers["content-type"].startswith("text/html")
    assert "This link doesn&#39;t work" in r.text and "<main" in r.text


async def test_the_api_still_answers_programs_in_json(client: Any) -> None:
    for path, headers in (("/p/nobody/nothing", {}), ("/api/v1/nothing-here", BROWSER)):
        r = await client.get(path, headers=headers)
        assert r.status_code == 404 and r.headers["content-type"] == "application/problem+json"
        assert r.json()["code"] == "not_found"


def test_the_plain_look_can_always_be_read() -> None:
    assert is_plain(None) and is_plain(INK) and is_plain("#202123") and not is_plain("#7a1f2b")
    for paper in ("#ffffff", PAPER, "#0b0b0c", "#18181b"):
        assert (contrast(ink_on(paper), paper) or 0) >= 4.5
    for colour in (INK, PAPER, "#ffd400", "#7a1f2b", "#2a8259"):
        assert (contrast(on_colour(colour), colour) or 0) >= 4.5
    assert contrast("not a colour", INK) is None
    assert reads_on(INK, "#ffffff", PAPER) and not reads_on("#ffd400", "#ffffff") and not reads_on("red", "#ffffff")
