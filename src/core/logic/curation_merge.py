"""Merges asked by the research_hub curation (spec 046, research R2 and R3).

A ``merge`` operation joins records of one entity type in the database, so
every link moves to the kept record, and logs the merge with the kept id
pinned, so ``assign_horizon_ids`` keeps that id and publishes the merged ids
as aliases with reason ``merge``.

* persons: ``PersonConsolidator.consolidate_pair`` (every person link);
* organizations and research groups: here, one transaction per merged
  record, ``record_merge`` before the loser is deleted.

A merged record that already resolves to the kept one (an earlier run did the
merge) gives ``already_matched`` and writes nothing.
"""

import sqlite3
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from loguru import logger

from src.adapters.database.horizon_id_store import record_merge
from src.core.logic.curation_rules import (
    ALREADY_MATCHED,
    APPLIED,
    INVALID,
    MERGE,
    MISSING_RECORD,
    CurationIds,
    CurationParse,
)
from src.core.logic.person_consolidator import PersonConsolidator

# (table, column) that point to an organization (data-model.md section 3).
ORGANIZATION_REFERENCES = (
    ("initiatives", "organization_id"),
    ("teams", "organization_id"),
    ("organization_persons", "organization_id"),
    ("organizational_units", "organization_id"),
    ("fellowships", "sponsor_id"),
    ("advisorships", "institution_id"),
    ("initiative_demandantes", "organization_id"),
    ("academic_educations", "institution_id"),
    ("professional_activities", "organization_id"),
)

# (table, column) that point to a research group (a team row).
GROUP_REFERENCES = (
    ("initiative_teams", "team_id"),
    ("group_knowledge_areas", "group_id"),
    ("team_member_contributions", "team_id"),
)

Hook = Callable[[Any, int, int], None]


def _table_columns(conn: sqlite3.Connection, table: str) -> set:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _repoint(
    conn: sqlite3.Connection, table: str, column: str, winner: int, loser: int
) -> None:
    """Moves ``column`` from loser to winner without repeated links: a row the
    winner already has stays as it is, the loser's copy is dropped."""
    if column not in _table_columns(conn, table):
        return
    conn.execute(
        f"UPDATE OR IGNORE {table} SET {column} = ? WHERE {column} = ?", (winner, loser)
    )
    conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (loser,))


def _merge_organization(
    conn, winner: int, loser: int, keep_hid: str, merged: List[str]
) -> None:
    if (
        conn.execute("SELECT 1 FROM organizations WHERE id = ?", (loser,)).fetchone()
        is None
    ):
        raise ValueError("organization not found")
    record_merge(conn, "organization", merged, winner, pinned_horizon_id=keep_hid)
    for table, column in ORGANIZATION_REFERENCES:
        _repoint(conn, table, column, winner, loser)
    conn.execute("DELETE FROM organizations WHERE id = ?", (loser,))


def _merge_research_group(
    conn, winner: int, loser: int, keep_hid: str, merged: List[str]
) -> None:
    if (
        conn.execute("SELECT 1 FROM research_groups WHERE id = ?", (loser,)).fetchone()
        is None
    ):
        raise ValueError("research group not found")
    record_merge(conn, "research_group", merged, winner, pinned_horizon_id=keep_hid)
    if "team_id" in _table_columns(conn, "team_members"):
        # A member of both groups keeps the row they have in the kept group.
        conn.execute(
            "DELETE FROM team_members WHERE team_id = ? AND person_id IN "
            "(SELECT person_id FROM team_members WHERE team_id = ?)",
            (loser, winner),
        )
        conn.execute(
            "UPDATE team_members SET team_id = ? WHERE team_id = ?", (winner, loser)
        )
    for table, column in GROUP_REFERENCES:
        _repoint(conn, table, column, winner, loser)
    if "item_ref" in _table_columns(conn, "source_document_items"):
        # Spec 021: the documents that described the loser now describe the
        # kept group, so a changed document updates it instead of recreating
        # the loser.
        conn.execute(
            "UPDATE OR IGNORE source_document_items SET item_ref = ? "
            "WHERE item_type = 'research_group' AND item_ref = ?",
            (str(winner), str(loser)),
        )
        conn.execute(
            "DELETE FROM source_document_items "
            "WHERE item_type = 'research_group' AND item_ref = ?",
            (str(loser),),
        )
    conn.execute("DELETE FROM research_groups WHERE id = ?", (loser,))
    conn.execute("DELETE FROM teams WHERE id = ?", (loser,))


_SQL_MERGES = {
    "organization": _merge_organization,
    "research_group": _merge_research_group,
}


def merge_records(
    db_path: str,
    entity_type: str,
    keep_row_id: Any,
    merged_row_id: Any,
    keep_horizon_id: str,
    merged_horizon_ids: List[str],
    person_hooks: Sequence[Hook] = (),
) -> None:
    """Merges one record into the kept one, in one transaction. Raises on any
    problem; nothing is written then."""
    if entity_type == "person":
        PersonConsolidator(db_path, merge_hooks=list(person_hooks)).consolidate_pair(
            keep_row_id,
            merged_row_id,
            pinned_horizon_id=keep_horizon_id,
            extra_candidates=merged_horizon_ids,
        )
        return
    merge = _SQL_MERGES[entity_type]
    conn = sqlite3.connect(db_path)
    try:
        with conn:
            merge(conn, keep_row_id, merged_row_id, keep_horizon_id, merged_horizon_ids)
    finally:
        conn.close()


def _outcome(
    op: Dict[str, Any], outcome: str, reason: Optional[str] = None, resolved=None
) -> Dict[str, Any]:
    return {
        "op_id": op["op_id"],
        "op": MERGE,
        "entity_type": op["entity_type"],
        "keep_horizon_id": op["keep_horizon_id"],
        "merged_horizon_ids": list(op["merged_horizon_ids"]),
        "resolved_horizon_id": resolved,
        "outcome": outcome,
        "reason": reason,
    }


def apply_curation_merges(
    db_path: str,
    parse: CurationParse,
    ids: CurationIds,
    person_hooks: Sequence[Hook] = (),
) -> List[Dict[str, Any]]:
    """Applies the valid merge operations in order (FR-011); one outcome per
    merge operation. Never raises for an operation: a failing merge is rolled
    back and reported ``invalid``."""
    outcomes = []
    for op in parse.operations:
        if op["op"] != MERGE:
            continue
        entity_type = op["entity_type"]
        keep = ids.resolve(op["keep_horizon_id"])
        if keep is None:
            outcomes.append(
                _outcome(op, MISSING_RECORD, "unknown or retired keep_horizon_id")
            )
            continue
        keep_type, keep_row, keep_hid = keep
        if keep_type != entity_type:
            outcomes.append(
                _outcome(
                    op,
                    INVALID,
                    f"{op['keep_horizon_id']} is not a {entity_type}",
                    keep_hid,
                )
            )
            continue

        pending: List[tuple] = []
        problem = None
        for merged_hid in op["merged_horizon_ids"]:
            resolved = ids.resolve(merged_hid)
            if resolved is None:
                problem = (MISSING_RECORD, f"unknown or retired id: {merged_hid}")
                break
            merged_type, merged_row, current = resolved
            if merged_type != entity_type:
                problem = (INVALID, f"{merged_hid} is not a {entity_type}")
                break
            if current == keep_hid:
                continue  # already merged into the kept record
            if all(row != merged_row for row, _, _ in pending):
                pending.append((merged_row, current, merged_hid))
        if problem:
            outcomes.append(_outcome(op, problem[0], problem[1], keep_hid))
            continue
        if not pending:
            outcomes.append(_outcome(op, ALREADY_MATCHED, None, keep_hid))
            continue

        failed = None
        for merged_row, current, merged_hid in pending:
            known_ids = list(dict.fromkeys([current, merged_hid]))
            try:
                merge_records(
                    db_path,
                    entity_type,
                    keep_row,
                    merged_row,
                    keep_hid,
                    known_ids,
                    person_hooks,
                )
            except Exception as exc:  # one bad merge never stops the others
                failed = f"merge failed: {type(exc).__name__}"
                logger.warning(
                    "Curation merge {} failed: {}", op["op_id"], type(exc).__name__
                )
                break
            ids.register_merge(keep_hid, known_ids)
        if failed:
            outcomes.append(_outcome(op, INVALID, failed, keep_hid))
        else:
            outcomes.append(_outcome(op, APPLIED, None, keep_hid))
    return outcomes


def merge_outcome_counts(outcomes: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for item in outcomes:
        counts[item["outcome"]] = counts.get(item["outcome"], 0) + 1
    return counts
