"""`notes` tags and per-face tags join the profile table, and `notes:<tag>` searches them like `does:`/`cares:`.

Real fixtures (profiles file Purroxy's card-profile job wrote, 2026-12-01, and the cards' Scryfall bulk entries):
Relentless Rats has the card-level notes `any-number-allowed` and `same-name-copies`; Henrika Domnathi's front face
has `drawback` and `symmetric`; Mila, Crafty Companion // Lukka, Wayward Bonder is a two-faced card whose faces
split its does/cares between them.
"""

from __future__ import annotations

import copy
import gzip
import json
import sqlite3
from typing import TYPE_CHECKING, Any

import pytest

from oracle_searcher.importer import build
from oracle_searcher.profiles import apply_profiles
from oracle_searcher.schema import PRINTINGS_ALIAS
from oracle_searcher.search import Unsupported, search
from tests.conftest import FIXTURES_DIR, TAGS_FIXTURE
from tests.test_profiles_import import PROFILES_JSON
from tests.test_profiles_search import names

if TYPE_CHECKING:
    from pathlib import Path

RATS_ID = "104ea189-14cd-420f-afdc-57b0f827ab8e"
HENRIKA_ID = "0c0845c3-f4b5-444e-8f42-da0c7dbf2841"
MILA_ID = "ee524e82-35c4-4cae-b65e-3e147eac2927"
NOTES_CARDS = FIXTURES_DIR / "profiles_notes_cards.jsonl"
NOTES_PRINTINGS = FIXTURES_DIR / "profiles_notes_printings.jsonl"
RATS = "Relentless Rats"
HENRIKA = "Henrika Domnathi // Henrika, Infernal Seer"
MILA = "Mila, Crafty Companion // Lukka, Wayward Bonder"


def _write(profiles: dict[str, Any], dest: Path) -> Path:
    with gzip.open(dest, "wt", encoding="utf-8") as out:
        json.dump(profiles, out)
    return dest


def _sample() -> dict[str, Any]:
    return json.loads(PROFILES_JSON.read_text())


def _tags(conn: sqlite3.Connection, oracle_id: str, kind: str) -> list[str]:
    rows = conn.execute("SELECT tag FROM card_profile_tags WHERE oracle_id = ? AND kind = ? ORDER BY tag", [oracle_id, kind])
    return [tag for (tag,) in rows]


def _applied(tmp_path: Path, profiles: dict[str, Any]) -> sqlite3.Connection:
    build(NOTES_CARDS, TAGS_FIXTURE, tmp_path / "c.sqlite", NOTES_PRINTINGS, tmp_path / "p.sqlite")
    conn = sqlite3.connect(tmp_path / "c.sqlite")
    apply_profiles(conn, _write(profiles, tmp_path / "profiles.json.gz"))
    conn.execute(f"ATTACH DATABASE '{tmp_path / 'p.sqlite'}' AS {PRINTINGS_ALIAS}")
    return conn


def test_card_level_notes_become_rows(tmp_path: Path) -> None:
    conn = _applied(tmp_path, _sample())
    assert _tags(conn, RATS_ID, "notes") == ["any-number-allowed", "same-name-copies"]
    assert _tags(conn, HENRIKA_ID, "notes") == ["drawback", "symmetric"]
    assert _tags(conn, MILA_ID, "notes") == []


def test_face_only_tags_become_card_rows(tmp_path: Path) -> None:
    """A tag only a face carries (new per-face notes such as turns-over-on-event) still reaches the card's rows.

    Derived from the real entries: today's file repeats every face tag at card level, so the card-level lists are
    emptied here to prove the faces are read on their own.
    """
    profiles = copy.deepcopy(_sample())
    for oracle_id in (MILA_ID, HENRIKA_ID):
        for kind in ("does", "cares", "notes"):
            profiles[oracle_id][kind] = []
    conn = _applied(tmp_path, profiles)
    assert _tags(conn, MILA_ID, "does") == [
        "adds-loyalty",
        "draws-cards",
        "fills-graveyard",
        "filters-cards",
        "reanimates",
        "removal",
    ]
    assert _tags(conn, MILA_ID, "cares") == ["creatures", "discard", "graveyard", "planeswalkers"]
    assert _tags(conn, HENRIKA_ID, "notes") == ["drawback", "symmetric"]


def test_face_tags_already_at_card_level_are_not_doubled(tmp_path: Path) -> None:
    conn = _applied(tmp_path, _sample())
    (count,) = conn.execute("SELECT COUNT(*) FROM card_profile_tags WHERE oracle_id = ?", [MILA_ID]).fetchone()
    assert count == 10


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> sqlite3.Connection:
    return _applied(tmp_path_factory.mktemp("notes"), _sample())


@pytest.fixture(scope="module")
def bare_db(tmp_path_factory: pytest.TempPathFactory) -> sqlite3.Connection:
    root = tmp_path_factory.mktemp("notes-bare")
    build(NOTES_CARDS, TAGS_FIXTURE, root / "c.sqlite", NOTES_PRINTINGS, root / "p.sqlite")
    conn = sqlite3.connect(root / "c.sqlite")
    conn.execute(f"ATTACH DATABASE '{root / 'p.sqlite'}' AS {PRINTINGS_ALIAS}")
    return conn


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("notes:same-name-copies", {RATS}),
        ("notes=any-number-allowed", {RATS}),
        ('notes:"drawback"', {HENRIKA}),
        ("NOTES:Symmetric", {HENRIKA}),
        ("notes:drawback or notes:same-name-copies", {RATS, HENRIKA}),
        ("notes:drawback does:removal", {HENRIKA}),
        ("-notes:drawback does:removal", {MILA}),
        ("notes:same-name-copies t:rat", {RATS}),
        ("notes:no-such-tag", set()),
        ("does:reanimates", {MILA}),
    ],
)
def test_notes_keyword_matches_cards_with_that_row(db: sqlite3.Connection, q: str, expected: set[str]) -> None:
    assert names(db, q) == expected


def test_kind_matters_drawback_is_a_notes_tag_not_a_does_tag(db: sqlite3.Connection) -> None:
    assert names(db, "does:drawback") == set()


@pytest.mark.parametrize("q", ["notes:drawback", "t:creature or notes:symmetric"])
def test_without_the_table_notes_is_unsupported(bare_db: sqlite3.Connection, q: str) -> None:
    with pytest.raises(Unsupported, match="card profiles"):
        search(bare_db, q)


@pytest.mark.parametrize("q", ["notes>drawback", "notes:/draw.*/"])
def test_operators_other_than_equality_are_unsupported(db: sqlite3.Connection, q: str) -> None:
    with pytest.raises(Unsupported):
        search(db, q)
