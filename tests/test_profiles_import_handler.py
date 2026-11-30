"""The import Lambda joins Purroxy's profiles file when CARD_PROFILES_S3_URI names one; unset, the build is unchanged."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

import pytest

from oracle_searcher.handlers import cards_store, import_handler
from oracle_searcher.profiles import has_profiles
from tests.test_import_handler import NEW_KEY, s3, scryfall  # noqa: F401 - pytest fixtures
from tests.test_profiles_import import gzipped_profiles

if TYPE_CHECKING:
    from pathlib import Path

ARTIFACTS_BUCKET = "purroxy-artifacts"
PROFILES_KEY = "card_profiles/profiles.json.gz"
SPARK_DOUBLE = "8dcb35e5-ae44-455f-86e3-4a77d496ff34"


@pytest.fixture
def no_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixture build is far under a full build's card count."""
    monkeypatch.setattr(import_handler, "check", lambda _path: [])
    monkeypatch.setattr(import_handler, "check_printings", lambda *_args: [])


def _published(s3, tmp_path: Path) -> sqlite3.Connection:  # noqa: F811
    cards_store.download_and_gunzip(s3, "cards-bucket", NEW_KEY, tmp_path / "out.sqlite")
    return sqlite3.connect(tmp_path / "out.sqlite")


def test_profiles_uri_joins_the_file(s3, scryfall, no_checks, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:  # noqa: F811
    s3.create_bucket(Bucket=ARTIFACTS_BUCKET)
    s3.upload_file(str(gzipped_profiles(tmp_path / "p.json.gz")), ARTIFACTS_BUCKET, PROFILES_KEY)
    monkeypatch.setenv("CARD_PROFILES_S3_URI", f"s3://{ARTIFACTS_BUCKET}/{PROFILES_KEY}")
    result = import_handler.handler({}, None)
    rows = _published(s3, tmp_path).execute(
        "SELECT kind, tag FROM card_profile_tags WHERE oracle_id = ? ORDER BY 1, 2", [SPARK_DOUBLE]
    )
    assert rows.fetchall() == [
        ("cares", "creatures"),
        ("cares", "planeswalkers"),
        ("does", "copies-creatures"),
        ("does", "copies-walker"),
    ]
    assert result["profile_rows"] == 20


def test_without_the_uri_no_table(s3, scryfall, no_checks, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:  # noqa: F811
    monkeypatch.delenv("CARD_PROFILES_S3_URI", raising=False)
    result = import_handler.handler({}, None)
    assert not has_profiles(_published(s3, tmp_path))
    assert "profile_rows" not in result


def test_an_empty_uri_means_off(s3, scryfall, no_checks, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:  # noqa: F811
    """Terraform's default is an empty string: the same as unset."""
    monkeypatch.setenv("CARD_PROFILES_S3_URI", "")
    import_handler.handler({}, None)
    assert not has_profiles(_published(s3, tmp_path))


def test_a_missing_profiles_file_fails_the_import(s3, scryfall, no_checks, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """A configured file that is not there is a broken setup: fail loudly, keep the old `latest`."""
    s3.create_bucket(Bucket=ARTIFACTS_BUCKET)
    monkeypatch.setenv("CARD_PROFILES_S3_URI", f"s3://{ARTIFACTS_BUCKET}/{PROFILES_KEY}")
    with pytest.raises(s3.exceptions.NoSuchKey):
        import_handler.handler({}, None)
    assert cards_store.read_latest_key(s3, "cards-bucket") == "cards/builds/old-build.sqlite.gz"
