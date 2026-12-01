"""Where the import Lambda gets the profiles file: env `CARD_PROFILES_S3_URI` (`s3://bucket/key`), unset or empty = off."""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import sqlite3
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from oracle_searcher.profiles.store import apply_profiles

if TYPE_CHECKING:
    from pathlib import Path

    from botocore.client import BaseClient

logger = logging.getLogger(__name__)

PROFILES_URI_ENV = "CARD_PROFILES_S3_URI"


def _bucket_and_key(uri: str) -> tuple[str, str]:
    parsed = urlparse(uri)
    if parsed.scheme != "s3" or not parsed.netloc or not parsed.path.strip("/"):
        msg = f"{PROFILES_URI_ENV} must be s3://bucket/key, got {uri!r}"
        raise ValueError(msg)
    return parsed.netloc, parsed.path.lstrip("/")


def apply_configured_profiles(s3: BaseClient, database: Path) -> dict[str, int]:
    """Join the configured profiles file into *database*; returns `{profile_cards, profile_rows}`, or {} when off.

    A configured file that cannot be read fails the import (the old build keeps serving) rather than shipping a
    card file without the table, which would quietly turn every `does:`/`cares:`/`notes:` search into Unsupported.
    """
    uri = os.environ.get(PROFILES_URI_ENV, "").strip()
    if not uri:
        logger.info("%s not set; building without card profiles", PROFILES_URI_ENV)
        return {}
    bucket, key = _bucket_and_key(uri)
    local = database.with_name("card_profiles.json.gz")
    body = s3.get_object(Bucket=bucket, Key=key)["Body"]
    with local.open("wb") as out:
        shutil.copyfileobj(body, out, length=1 << 20)
    with contextlib.closing(sqlite3.connect(database)) as conn:
        counts = apply_profiles(conn, local)
    logger.info("joined card profiles from %s: %s", uri, counts)
    return {"profile_cards": counts["cards"], "profile_rows": counts["rows"]}
