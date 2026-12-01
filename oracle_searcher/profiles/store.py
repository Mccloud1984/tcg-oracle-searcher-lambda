"""The optional `card_profile_tags` table: Purroxy's card profiles joined into the card file at import.

Purroxy's card-profile job reads each card's rules text with an AI and writes one gzip JSON file,
`{oracle_id: {name, does: [tag], cares: [tag], notes: [tag], faces?: [{name, does, cares, notes}], text_hash,
prompt_version}}`. Each card gets one row per tag of each kind, card level and every face together (a tag only a face
carries still finds the card); those rows back the `does:`/`cares:`/`notes:` keywords. A card file built without a
profiles file has no table at all, and the keywords then answer Unsupported (see `keywords`).
"""

from __future__ import annotations

import gzip
import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

PROFILE_TABLE = "card_profile_tags"
SEARCHABLE_KINDS = ("does", "cares", "notes")

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS {PROFILE_TABLE} (
    oracle_id TEXT NOT NULL,
    kind      TEXT NOT NULL,
    tag       TEXT NOT NULL,
    PRIMARY KEY (oracle_id, kind, tag)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS {PROFILE_TABLE}_kind_tag ON {PROFILE_TABLE}(kind, tag, oracle_id);
"""


def load_profiles(path: str | Path) -> dict[str, dict[str, Any]]:
    """Read the gzip JSON profiles file Purroxy writes."""
    with gzip.open(path, "rt", encoding="utf-8") as source:
        return json.load(source)


def _parts(profile: dict[str, Any]) -> list[dict[str, Any]]:
    """The card-level profile and each of its faces, all of which describe the card."""
    return [profile, *(profile.get("faces") or ())]


def _rows(profiles: dict[str, dict[str, Any]]) -> list[tuple[str, str, str]]:
    rows = {
        (oracle_id, kind, str(tag).lower())
        for oracle_id, profile in profiles.items()
        for part in _parts(profile)
        for kind in SEARCHABLE_KINDS
        for tag in part.get(kind) or ()
    }
    return sorted(rows)


def apply_profiles(conn: sqlite3.Connection, path: str | Path) -> dict[str, int]:
    """Replace the card file's profile rows with the ones in the profiles file at *path*; returns counts."""
    profiles = load_profiles(path)
    rows = _rows(profiles)
    with conn:
        conn.executescript(_SCHEMA)
        conn.execute(f"DELETE FROM {PROFILE_TABLE}")
        conn.executemany(f"INSERT INTO {PROFILE_TABLE} (oracle_id, kind, tag) VALUES (?, ?, ?)", rows)
    return {"cards": len(profiles), "rows": len(rows)}


def has_profiles(conn: sqlite3.Connection) -> bool:
    """Whether this card file was built with a profiles file."""
    found = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", [PROFILE_TABLE]).fetchone()
    return found is not None
