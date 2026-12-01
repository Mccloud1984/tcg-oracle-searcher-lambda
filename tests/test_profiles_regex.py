"""A regex on a profile keyword answers Unsupported, never a silent zero.

Sylvan's parser lowers a plain-literal regex (`o:/draw/`) to a substring search (`o:draw`), which is the same thing
for text fields. For `does:`/`cares:`/`notes:` the `:` means an exact tag, so the lowered `does:draw` matched no card
and the query quietly answered zero cards (found 2026-12-01). Real fixtures: see test_profiles_search.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oracle_searcher.search import Unsupported, search
from tests.test_profiles_search import AJANI, CRYO, _build, names

if TYPE_CHECKING:
    import sqlite3


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> sqlite3.Connection:
    return _build(tmp_path_factory.mktemp("profiles-regex"), profiles=True)


@pytest.mark.parametrize(
    "q",
    ["does:/draw/", "cares:/creatures/", "notes:/drawback/", "does:/adds-loyalty/", "t:creature does:/copies/", "-does:/copies/"],
)
def test_literal_regex_on_a_profile_keyword_is_unsupported(db: sqlite3.Connection, q: str) -> None:
    with pytest.raises(Unsupported):
        search(db, q)


def test_plain_tag_is_still_exact(db: sqlite3.Connection) -> None:
    assert names(db, "does:adds-loyalty") == {AJANI, CRYO}
    assert names(db, "does:adds") == set()


def test_literal_regex_on_text_fields_still_works(db: sqlite3.Connection) -> None:
    """Sylvan's lowering is untouched for every other field: `o:/loyalty/` is still a substring search."""
    assert AJANI in names(db, "o:/loyalty/")
