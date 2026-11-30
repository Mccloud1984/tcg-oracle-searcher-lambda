"""`does:<tag>` and `cares:<tag>` find cards by their profile rows, combined with every other filter.

Real fixtures (see test_profiles_import): Gogo and Rings of Brighthearth copy an ability and care about activated
abilities; Spark Double copies a planeswalker; Ajani Steadfast and Way of the Cryomancer add loyalty.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

import pytest

from oracle_searcher import lookups
from oracle_searcher.importer import build
from oracle_searcher.profiles import apply_profiles
from oracle_searcher.schema import PRINTINGS_ALIAS
from oracle_searcher.search import Unsupported, search
from tests.conftest import TAGS_FIXTURE
from tests.test_profiles_import import PROFILE_CARDS, PROFILE_PRINTINGS, gzipped_profiles

if TYPE_CHECKING:
    from pathlib import Path

GOGO = "Gogo, Master of Mimicry"
RINGS = "Rings of Brighthearth"
SPARK = "Spark Double"
AJANI = "Ajani Steadfast"
CRYO = "Way of the Cryomancer"


def _build(root: Path, *, profiles: bool) -> sqlite3.Connection:
    build(PROFILE_CARDS, TAGS_FIXTURE, root / "c.sqlite", PROFILE_PRINTINGS, root / "p.sqlite")
    conn = sqlite3.connect(root / "c.sqlite")
    if profiles:
        apply_profiles(conn, gzipped_profiles(root / "profiles.json.gz"))
    conn.execute(f"ATTACH DATABASE '{root / 'p.sqlite'}' AS {PRINTINGS_ALIAS}")
    return conn


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> sqlite3.Connection:
    return _build(tmp_path_factory.mktemp("profiles"), profiles=True)


@pytest.fixture(scope="module")
def bare_db(tmp_path_factory: pytest.TempPathFactory) -> sqlite3.Connection:
    return _build(tmp_path_factory.mktemp("bare"), profiles=False)


def names(conn: sqlite3.Connection, q: str) -> set[str]:
    return {card["name"] for card in search(conn, q, page_size=50).data}


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("does:copies-ability", {GOGO, RINGS}),
        ("cares:activated-abilities", {GOGO, RINGS}),
        ("does:copies-walker", {SPARK}),
        ("does:adds-loyalty", {AJANI, CRYO}),
        ("does=adds-loyalty", {AJANI, CRYO}),
        ('does:"adds-loyalty"', {AJANI, CRYO}),
        ("DOES:Adds-Loyalty", {AJANI, CRYO}),
        ("does:no-such-tag", set()),
    ],
)
def test_keyword_matches_cards_with_that_row(db: sqlite3.Connection, q: str, expected: set[str]) -> None:
    assert names(db, q) == expected


def test_kind_matters_creatures_is_a_cares_tag_not_a_does_tag(db: sqlite3.Connection) -> None:
    assert names(db, "cares:creatures") == {SPARK, AJANI}
    assert names(db, "does:creatures") == set()


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("does:adds-loyalty c:w", {AJANI}),
        ("does:adds-loyalty id<=u", {CRYO}),
        ("cares:activated-abilities t:artifact", {RINGS}),
        ("cares:activated-abilities -t:artifact", {GOGO}),
        ("-does:copies-ability cares:planeswalkers", {SPARK, AJANI, CRYO}),
        ("does:copies-ability or does:copies-walker", {GOGO, RINGS, SPARK}),
        ("does:adds-loyalty legal:commander", {AJANI, CRYO}),
        ("does:adds-loyalty cares:creatures", {AJANI}),
        ("does:copies-ability prefer:usd-low", {GOGO, RINGS}),
        ("does:copies-ability game:paper", {GOGO, RINGS}),
    ],
)
def test_combines_with_other_filters(db: sqlite3.Connection, q: str, expected: set[str]) -> None:
    assert names(db, q) == expected


def test_prints_lookup_reads_profiles_too(db: sqlite3.Connection) -> None:
    result = lookups.prints(db, {"q": "does:copies-walker", "summary": True}, lambda: None)
    assert {printing["name"] for printing in result["data"]} == {SPARK}


def test_prints_lookup_without_the_table_is_unsupported(bare_db: sqlite3.Connection) -> None:
    with pytest.raises(Unsupported, match="card profiles"):
        lookups.prints(bare_db, {"q": "does:copies-walker"}, lambda: None)


@pytest.mark.parametrize("q", ["does:adds-loyalty", "cares:creatures", "t:creature or does:copies-walker"])
def test_without_the_table_the_keywords_are_unsupported(bare_db: sqlite3.Connection, q: str) -> None:
    """A card file built without profiles answers Unsupported (Purroxy then reads its own copy), never zero cards."""
    with pytest.raises(Unsupported, match="card profiles"):
        search(bare_db, q)


def test_without_the_table_other_queries_still_run(bare_db: sqlite3.Connection) -> None:
    assert names(bare_db, "t:planeswalker") == {AJANI}


@pytest.mark.parametrize("q", ["does>adds-loyalty", "cares</creat/"])
def test_operators_other_than_equality_are_unsupported(db: sqlite3.Connection, q: str) -> None:
    with pytest.raises(Unsupported):
        search(db, q)
