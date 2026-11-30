"""A regex sees oracle text line by line, as Scryfall's does.

Scryfall matches `^` and `$` at every line of the oracle text, and neither `.` nor a negated bracket (`[^}]`) crosses a
line break: live counts 2026-11-29, `o:/^flying$/` -> 2629 cards (100 when `^`/`$` only match the whole text's ends),
`o:/flying.vigilance/` -> 0 and `o:/flying[^a]vigilance/` -> 0 (5 cards have "Flying" and "Vigilance" on adjacent lines). That is PostgreSQL's
newline-sensitive matching. Python's `re` anchored only at the text's ends, so Purroxy's cost-reducer ask
(`o:/(^|— )...spells you cast cost ... less/`) missed every card whose reduction is not on its first line: 28 cards
against Scryfall's 52, Jhoira's Familiar among the misses. Real cards from the Scryfall oracle bulk file
(`tests/fixtures/cost_reducer_cards.jsonl`, `oracle_cards_sample.jsonl`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oracle_searcher.search import search
from tests.helpers import insert_card, insert_named_card, make_db

if TYPE_CHECKING:
    import sqlite3

GRIST = "Grist, the Hunger Tide"  # "...its other types." ends line 1, "+1: Create ... this process." is line 2

# Purroxy's planeswalker cost-reducer ask (backend/app/services/card_pipeline/ask_costs.py, 2026-11-29).
PLANESWALKER_COST_ASK = (
    r"(o:/(^|— )[a-z, ]*(planeswalker|legendary|historic|permanent|noncreature) [a-z, ]*spells?( you (cast|play))?"
    r"[a-z ]* costs? (up to )?(\{[^}]+\})+ less/ or o:/(^|— )(the [a-z]+ )?((white|blue|black|red|green) )?spells?"
    r"( you (cast|play))?( each turn)?( of the chosen type)? costs? (up to )?(\{[^}]+\})+ less/) -t:land"
)


@pytest.fixture(scope="module")
def db() -> sqlite3.Connection:
    conn = make_db()
    insert_named_card(conn, GRIST)
    for line in (Path(__file__).parent / "fixtures" / "cost_reducer_cards.jsonl").read_text().splitlines():
        insert_card(conn, json.loads(line))
    return conn


def _names(conn: sqlite3.Connection, q: str) -> set[str]:
    return {card["name"] for card in search(conn, q).data}


def test_caret_matches_at_the_start_of_a_later_line(db: sqlite3.Connection) -> None:
    assert _names(db, r"o:/^\+1: create/") == {GRIST}


def test_dollar_matches_at_the_end_of_an_earlier_line(db: sqlite3.Connection) -> None:
    assert _names(db, r"o:/repeat this process\.$/") == {GRIST}


def test_dot_does_not_cross_a_line_break(db: sqlite3.Connection) -> None:
    assert _names(db, r"o:/other types\..\+1/") == set()


def test_negated_bracket_does_not_cross_a_line_break(db: sqlite3.Connection) -> None:
    assert _names(db, r"o:/other types\.[^a]\+1/") == set()


def test_negated_bracket_still_matches_other_characters(db: sqlite3.Connection) -> None:
    assert _names(db, r"o:/other[^a]types/") == {GRIST}


def test_purroxy_cost_ask_finds_reductions_on_any_line(db: sqlite3.Connection) -> None:
    # Scryfall returns all four for this query (live, 2026-11-29); Bard Class's and Jhoira's Familiar's reductions
    # start a later line, so only `^` at a line start reaches them.
    assert _names(db, PLANESWALKER_COST_ASK) == {"Bard Class", "Blood Funnel", "Helm of Awakening", "Jhoira's Familiar"}


def test_a_leading_close_bracket_stays_a_member(db: sqlite3.Connection) -> None:
    # "[^]x]" is "anything but ] or x": the inserted line break must not close the bracket early.
    assert _names(db, r"o:/other[^]x]types/") == {GRIST}
    assert _names(db, r"o:/other types[^]x]\+1/") == set()


def test_an_escaped_close_bracket_stays_a_member(db: sqlite3.Connection) -> None:
    assert _names(db, r"o:/other[^\]x]types/") == {GRIST}
