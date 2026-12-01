"""Card profiles join the card file at import: `card_profile_tags(oracle_id, kind, tag)`, only when a file is given.

Fixtures are real: the five cards' Scryfall oracle_cards entries (bulk export 2026-11-29) and their entries in the
profiles file Purroxy's card-profile job wrote (prompt 9df083abad28, 2026-11-30).
"""

from __future__ import annotations

import gzip
import shutil
import sqlite3
import sys
from typing import TYPE_CHECKING

from oracle_searcher import importer
from oracle_searcher.importer import build
from oracle_searcher.profiles import apply_profiles, has_profiles
from tests.conftest import FIXTURES_DIR, TAGS_FIXTURE

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

PROFILE_CARDS = FIXTURES_DIR / "profiles_cards.jsonl"
PROFILE_PRINTINGS = FIXTURES_DIR / "profiles_printings.jsonl"
PROFILES_JSON = FIXTURES_DIR / "profiles_sample.json"
GOGO = "61586052-7d69-489c-84c4-0359228d131b"
AJANI = "90249526-1875-450a-882d-bf6f6bfd37a6"


def gzipped_profiles(dest: Path) -> Path:
    """The fixture profiles in the shape Purroxy uploads: gzip JSON keyed by oracle id."""
    with PROFILES_JSON.open("rb") as src, gzip.open(dest, "wb") as out:
        shutil.copyfileobj(src, out)
    return dest


def build_cards(root: Path) -> Path:
    out = root / "c.sqlite"
    build(PROFILE_CARDS, TAGS_FIXTURE, out)
    return out


def test_apply_writes_does_and_cares_rows_per_card(tmp_path: Path) -> None:
    db = build_cards(tmp_path)
    with sqlite3.connect(db) as conn:
        counts = apply_profiles(conn, gzipped_profiles(tmp_path / "p.json.gz"))
        rows = conn.execute("SELECT kind, tag FROM card_profile_tags WHERE oracle_id = ? ORDER BY kind, tag", [AJANI]).fetchall()
    assert rows == [
        ("cares", "creatures"),
        ("cares", "loyalty-abilities"),
        ("cares", "planeswalkers"),
        ("does", "adds-loyalty"),
        ("does", "adds-plus-counters"),
        ("does", "protects"),
        ("does", "pumps-creatures"),
    ]
    assert counts == {"cards": 8, "rows": 38}


def test_does_cares_and_notes_all_become_rows(tmp_path: Path) -> None:
    """`notes` became searchable rows too (`notes:<tag>`, owner 2026-12-01; until then only `does` and `cares`)."""
    db = build_cards(tmp_path)
    with sqlite3.connect(db) as conn:
        apply_profiles(conn, gzipped_profiles(tmp_path / "p.json.gz"))
        kinds = {kind for (kind,) in conn.execute("SELECT DISTINCT kind FROM card_profile_tags")}
    assert kinds == {"does", "cares", "notes"}


def test_tags_are_indexed_by_kind_and_tag(tmp_path: Path) -> None:
    db = build_cards(tmp_path)
    with sqlite3.connect(db) as conn:
        apply_profiles(conn, gzipped_profiles(tmp_path / "p.json.gz"))
        plan = conn.execute(
            "EXPLAIN QUERY PLAN SELECT oracle_id FROM card_profile_tags WHERE kind = 'does' AND tag = 'copies-ability'"
        ).fetchall()
    assert "USING COVERING INDEX" in plan[0][-1] or "USING INDEX" in plan[0][-1]


def test_reapplying_replaces_rather_than_doubles(tmp_path: Path) -> None:
    db = build_cards(tmp_path)
    profiles = gzipped_profiles(tmp_path / "p.json.gz")
    with sqlite3.connect(db) as conn:
        apply_profiles(conn, profiles)
        apply_profiles(conn, profiles)
        (count,) = conn.execute("SELECT COUNT(*) FROM card_profile_tags WHERE oracle_id = ?", [GOGO]).fetchone()
    assert count == 2


def test_without_profiles_there_is_no_table(tmp_path: Path) -> None:
    db = build_cards(tmp_path)
    with sqlite3.connect(db) as conn:
        assert not has_profiles(conn)
        apply_profiles(conn, gzipped_profiles(tmp_path / "p.json.gz"))
        assert has_profiles(conn)


def test_cli_profiles_flag_joins_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = tmp_path / "cli.sqlite"
    argv = ["importer", "--cards", str(PROFILE_CARDS), "--tags", str(TAGS_FIXTURE), "--out", str(out)]
    argv += ["--profiles", str(gzipped_profiles(tmp_path / "p.json.gz"))]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(importer, "check", lambda _path: [])
    importer.main()
    with sqlite3.connect(out) as conn:
        (count,) = conn.execute("SELECT COUNT(*) FROM card_profile_tags").fetchone()
    assert count == 38


def test_cli_without_the_flag_builds_no_table(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = tmp_path / "cli.sqlite"
    monkeypatch.setattr(sys, "argv", ["importer", "--cards", str(PROFILE_CARDS), "--tags", str(TAGS_FIXTURE), "--out", str(out)])
    monkeypatch.setattr(importer, "check", lambda _path: [])
    importer.main()
    with sqlite3.connect(out) as conn:
        assert not has_profiles(conn)
