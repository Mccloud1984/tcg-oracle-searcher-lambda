"""The `does:<tag>`, `cares:<tag>` and `notes:<tag>` search keywords over the `card_profile_tags` table.

Sylvan's parser reads a keyword only when `api.parsing.db_info` lists it. Rather than edit that Sylvan file, `register`
adds our entries to its lookup tables when this module is imported (by `oracle_searcher.sqlite_compiler`, before
any query is parsed), the same way `db_info` itself fills them from `DB_COLUMNS`. It also keeps Sylvan's
`lower_literal_regexes` pass off our leaves: that pass turns `x:/draw/` into the substring search `x:draw`, but our `:`
is an exact tag, so `does:/draw/` would quietly match nothing instead of answering Unsupported. None is Scryfall's: its syntax has
no `does:` or `cares:` (checked 2026-11-30) and no `notes:` (checked 2026-12-01, scryfall.com/docs/syntax), and
Sylvan's own keyword table has none of the three, so no Scryfall query changes meaning.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from api.parsing import db_info, hand_parser, rewrite
from api.parsing.db_info import FieldInfo, FieldType, ParserClass
from api.parsing.nodes import AndNode, BinaryOperatorNode, NotNode, OrNode, RegexValueNode
from oracle_searcher.profiles.store import PROFILE_TABLE, has_profiles

if TYPE_CHECKING:
    import sqlite3

    from api.parsing.nodes import Query, QueryNode

# Attribute (db column) name -> profile kind. The attribute names never reach SQL as columns.
PROFILE_KINDS = {"card_profile_does": "does", "card_profile_cares": "cares", "card_profile_notes": "notes"}

PROFILE_FIELD_INFOS = [
    FieldInfo(db_column_name=column, field_type=FieldType.TEXT, search_aliases=[kind], parser_class=ParserClass.TEXT)
    for column, kind in PROFILE_KINDS.items()
]

MISSING_TABLE_REASON = "does:/cares:/notes: need card profiles, and this card file was built without them"


def register() -> None:
    """Teach Sylvan's parser the profile keywords (idempotent)."""
    for info in PROFILE_FIELD_INFOS:
        if info in db_info.DB_COLUMNS:
            continue
        db_info.DB_COLUMNS.append(info)
        db_info.COLNAME_TO_FIELD_INFOS.setdefault(info.db_column_name, []).append(info)
        db_info.PARSER_CLASS_TO_FIELD_INFOS.setdefault(info.parser_class, []).append(info)
        db_info.KNOWN_CARD_ATTRIBUTES.add(info.db_column_name)
        db_info.SEARCH_NAME_TO_DB_NAME[info.db_column_name] = info.db_column_name
        for alias in info.search_aliases:
            db_info.ALIAS_TO_FIELD_INFOS.setdefault(alias, []).append(info)
            db_info.KNOWN_CARD_ATTRIBUTES.add(alias)
            db_info.SEARCH_NAME_TO_DB_NAME[alias] = info.db_column_name
            hand_parser._ALIAS_TO_PC[alias] = info.parser_class
    _register_rewrite()


def _profile_regex_leaves(node: QueryNode) -> list[tuple[BinaryOperatorNode, RegexValueNode]]:
    """Every profile-keyword leaf under *node* whose value is a regex, with that regex."""
    if isinstance(node, (AndNode, OrNode)):
        return [leaf for operand in node.operands for leaf in _profile_regex_leaves(operand)]
    if isinstance(node, NotNode):
        return _profile_regex_leaves(node.operand)
    is_profile = isinstance(node, BinaryOperatorNode) and getattr(node.lhs, "attribute_name", None) in PROFILE_KINDS
    return [(node, node.rhs)] if is_profile and isinstance(node.rhs, RegexValueNode) else []


def lower_literal_regexes_except_profiles(query: Query) -> Query:
    """Sylvan's `lower_literal_regexes`, with profile leaves keeping their regex (the compiler then refuses it)."""
    kept = _profile_regex_leaves(query.root)
    query = rewrite.lower_literal_regexes(query)
    for leaf, regex in kept:
        leaf.rhs = regex
    return query


def _register_rewrite() -> None:
    """Swap Sylvan's regex-lowering pass for the profile-aware one in its rewrite pipeline (idempotent)."""
    rewrite._REWRITE_PASSES = tuple(  # patched here so nothing under api/ changes
        lower_literal_regexes_except_profiles if rewrite_pass is rewrite.lower_literal_regexes else rewrite_pass
        for rewrite_pass in rewrite._REWRITE_PASSES
    )


def tag_exists_sql(column: str, tag: str, params: list[Any]) -> str:
    """SQL true when the card (alias `card`) has the profile row `(kind of column, tag)`."""
    params.extend([PROFILE_KINDS[column], tag.lower()])
    return f"EXISTS (SELECT 1 FROM {PROFILE_TABLE} AS profile WHERE profile.kind = ? AND profile.tag = ? AND profile.oracle_id = card.oracle_id)"


def uses_profiles(where_sql: str) -> bool:
    """Whether a compiled clause reads the profile table (the table name only ever comes from `tag_exists_sql`)."""
    return PROFILE_TABLE in where_sql


def profiles_missing(conn: sqlite3.Connection, where_sql: str) -> bool:
    """Whether *where_sql* needs the profile table and *conn*'s card file has none."""
    return uses_profiles(where_sql) and not has_profiles(conn)


register()
