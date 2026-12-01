"""Card profiles (ours, not Sylvan's): an optional table of AI-read card roles and the `does:`/`cares:`/`notes:` keywords.

Kept in this package so merges from Sylvan Librarian stay easy: nothing under `api/` changes.
"""

from oracle_searcher.profiles.store import PROFILE_TABLE, apply_profiles, has_profiles, load_profiles

__all__ = ["PROFILE_TABLE", "apply_profiles", "has_profiles", "load_profiles"]
