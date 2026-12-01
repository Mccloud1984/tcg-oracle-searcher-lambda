"""Answer Unsupported for `does:`/`cares:`/`notes:` on a card file built without profiles, never a silent zero-card result."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oracle_searcher.profiles.keywords import MISSING_TABLE_REASON, profiles_missing
from oracle_searcher.sqlite_compiler import Unsupported

if TYPE_CHECKING:
    import sqlite3


def require_profiles(conn: sqlite3.Connection, where_sql: str) -> None:
    """Raise `Unsupported` when *where_sql* reads card profiles and *conn*'s card file has none."""
    if profiles_missing(conn, where_sql):
        raise Unsupported(MISSING_TABLE_REASON)
