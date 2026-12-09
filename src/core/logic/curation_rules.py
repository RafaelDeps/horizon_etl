"""Rules of the research_hub curation file (spec 046).

The curation file (``data/curation/horizon_curations.json``) is a versioned
source of the weekly run, written by research_hub and merged by Pull Request.
This module is pure: it parses and validates the file text, orders the valid
operations, marks the superseded ones, gives the outcome of a field
correction, resolves ``horizon_id``s through aliases and builds the run report.

Contract: specs/046-research-hub-curation/contracts/curation-file.md.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.core.logic.pii_anonymizer import _CPF_RE, _PHONE_RE

FORMAT_VERSION = 1

SET_FIELD = "set_field"
MERGE = "merge"
OPS = (SET_FIELD, MERGE)

ENTITY_TYPES = ("person", "research_group", "initiative", "organization")

# FR-005: the (entity_type, field) pairs a set_field may change.
SET_FIELDS = {
    ("person", "campus"),
    ("research_group", "campus"),
    ("initiative", "campus"),
    ("person", "name"),
    ("initiative", "status"),
    ("organization", "name"),
}
CAMPUS_PREFIX = "campus:"

# FR-006a: the entity types a merge may join.
MERGE_TYPES = ("person", "organization", "research_group")

# Outcomes (data-model.md section 2), in report order.
APPLIED = "applied"
ALREADY_MATCHED = "already_matched"
CONFLICT = "conflict"
INVALID = "invalid"
MISSING_RECORD = "missing_record"
SUPERSEDED = "superseded"
OUTCOMES = (APPLIED, ALREADY_MATCHED, CONFLICT, INVALID, MISSING_RECORD, SUPERSEDED)

# File status.
FILE_READ = "read"
FILE_MISSING = "missing"
FILE_REJECTED = "rejected"

_COMMON_FIELDS = ("op_id", "op", "entity_type", "reason", "author", "created_at")
_SET_FIELD_FIELDS = ("horizon_id", "field", "new_value")
_MERGE_FIELDS = ("keep_horizon_id", "merged_horizon_ids")

# The operation fields a report may show (never reason, author or values).
_PUBLIC_FIELDS = (
    "op_id",
    "op",
    "entity_type",
    "horizon_id",
    "field",
    "keep_horizon_id",
    "merged_horizon_ids",
)

_CREATED_AT = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
)


@dataclass
class CurationEntry:
    """One operation of the file, in file order. ``outcome`` is None for a
    valid operation, ``invalid`` or ``superseded`` otherwise."""

    index: int
    op_id: Optional[str]
    op: Dict[str, Any] = field(repr=False)
    outcome: Optional[str] = None
    reason: Optional[str] = None
    personal_data: bool = field(default=False, repr=False)

    def safe_view(self) -> Dict[str, Any]:
        """The fields a report may publish. An entry with personal data shows
        only the fields whose values hold none."""
        view = {}
        for key in _PUBLIC_FIELDS:
            if key not in self.op:
                continue
            value = self.op[key]
            if self.personal_data and _has_personal_data(value):
                continue
            view[key] = value
        return view


@dataclass
class CurationParse:
    file_status: str
    file_reason: Optional[str] = None
    entries: List[CurationEntry] = field(default_factory=list)

    @property
    def operations(self) -> List[Dict[str, Any]]:
        """The valid operations, in application order (``created_at``, then
        ``op_id``; FR-011)."""
        valid = [e.op for e in self.entries if e.outcome is None]
        return sorted(valid, key=_order_key)


def _order_key(op: Dict[str, Any]) -> Tuple[datetime, str]:
    return (_parse_time(op["created_at"]), str(op["op_id"]))


def _parse_time(text: str) -> datetime:
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return value.astimezone(timezone.utc)


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def _has_personal_data(value: Any) -> bool:
    return any(_CPF_RE.search(s) or _PHONE_RE.search(s) for s in _strings(value))


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _validate(op: Dict[str, Any]) -> Optional[str]:
    """The reason an operation is invalid, or None (FR-002, FR-005, FR-006a,
    FR-014)."""
    if _has_personal_data(op):
        return "personal data"
    for key in _COMMON_FIELDS:
        if _blank(op.get(key)):
            return f"missing field: {key}"
    kind = op["op"]
    if kind not in OPS:
        return f"unknown op: {kind}"
    entity_type = op["entity_type"]
    if entity_type not in ENTITY_TYPES:
        return f"unknown entity_type: {entity_type}"
    if not isinstance(op["created_at"], str) or not _CREATED_AT.match(op["created_at"]):
        return "bad created_at"
    try:
        _parse_time(op["created_at"])
    except ValueError:
        return "bad created_at"

    if kind == SET_FIELD:
        for key in _SET_FIELD_FIELDS:
            if _blank(op.get(key)):
                return f"missing field: {key}"
        if (entity_type, op["field"]) not in SET_FIELDS:
            return f"field not accepted: {entity_type}.{op['field']}"
        if not isinstance(op["new_value"], str):
            return "new_value is not text"
        if op["field"] == "campus" and not op["new_value"].startswith(CAMPUS_PREFIX):
            return "new_value is not a campus id"
        old = op.get("old_value")
        if old is not None and not isinstance(old, str):
            return "old_value is not text"
        return None

    for key in _MERGE_FIELDS:
        value = op.get(key)
        if _blank(value) or value == []:
            return f"missing field: {key}"
    if entity_type not in MERGE_TYPES:
        return f"merge not accepted: {entity_type}"
    merged = op["merged_horizon_ids"]
    if not isinstance(merged, list) or any(
        _blank(m) or not isinstance(m, str) for m in merged
    ):
        return "merged_horizon_ids is not a list of ids"
    if op["keep_horizon_id"] in merged:
        return "keep_horizon_id among merged_horizon_ids"
    if len(set(merged)) != len(merged):
        return "repeated merged_horizon_ids"
    return None


def parse_curations(text: Optional[str]) -> CurationParse:
    """Reads the curation file text (None when the file does not exist).
    Never raises: a bad file is ``rejected``, a bad operation ``invalid``."""
    if text is None:
        return CurationParse(FILE_MISSING)
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError, ValueError):
        return CurationParse(FILE_REJECTED, "not valid JSON")
    if not isinstance(data, dict):
        return CurationParse(FILE_REJECTED, "not a JSON object")
    version = data.get("format_version")
    if version != FORMAT_VERSION:
        return CurationParse(FILE_REJECTED, f"unknown format_version {version}")
    operations = data.get("operations")
    if not isinstance(operations, list):
        return CurationParse(FILE_REJECTED, "operations is not a list")

    result = CurationParse(FILE_READ)
    for index, raw in enumerate(operations):
        op = raw if isinstance(raw, dict) else {}
        op_id = op.get("op_id") if isinstance(op.get("op_id"), str) else None
        entry = CurationEntry(index=index, op_id=op_id, op=dict(op))
        if not isinstance(raw, dict):
            entry.outcome, entry.reason = INVALID, "operation is not an object"
        else:
            reason = _validate(op)
            if reason:
                entry.outcome, entry.reason = INVALID, reason
                entry.personal_data = reason == "personal data"
                if entry.personal_data and op_id and _has_personal_data(op_id):
                    entry.op_id = None
        if (
            entry.outcome is None
            and op.get("op") == SET_FIELD
            and "old_value" not in op
        ):
            entry.op["old_value"] = None
        result.entries.append(entry)

    # Duplicate op_id: both invalid (FR-002).
    seen: Dict[str, List[CurationEntry]] = {}
    for entry in result.entries:
        if entry.op_id is not None:
            seen.setdefault(entry.op_id, []).append(entry)
    for group in seen.values():
        if len(group) > 1:
            for entry in group:
                entry.outcome, entry.reason = INVALID, "duplicate op_id"

    # Two set_field on the same record and field: the latest wins.
    latest: Dict[Tuple[str, str], CurationEntry] = {}
    for entry in sorted(
        (e for e in result.entries if e.outcome is None and e.op["op"] == SET_FIELD),
        key=lambda e: _order_key(e.op),
    ):
        key = (entry.op["horizon_id"], entry.op["field"])
        previous = latest.get(key)
        if previous is not None:
            previous.outcome = SUPERSEDED
            previous.reason = f"superseded by {entry.op_id}"
        latest[key] = entry
    return result


def set_field_outcome(
    source_value: Optional[str], old_value: Optional[str], new_value: str
) -> str:
    """FR-009: ``already_matched`` when the source already gives the new
    value, ``applied`` when it still gives the value the curator saw,
    ``conflict`` when the source changed after the correction (the correction
    still wins)."""
    if source_value == new_value:
        return ALREADY_MATCHED
    if source_value == old_value:
        return APPLIED
    return CONFLICT


class CurationIds:
    """Resolves a ``horizon_id`` to the current record, following aliases
    (FR-010). Built from the current id rows (``entity_type``, ``id``,
    ``horizon_id``) and the alias rows (``alias_horizon_id``, ``horizon_id``)."""

    def __init__(
        self, rows: Iterable[Dict[str, Any]], aliases: Iterable[Dict[str, Any]]
    ):
        self._current: Dict[str, Tuple[str, Any]] = {}
        for row in rows:
            row_id = row["id"] if "id" in row else row["entity_id"]
            self._current[row["horizon_id"]] = (row["entity_type"], row_id)
        self._alias: Dict[str, Optional[str]] = {}
        for alias in aliases:
            name = alias.get("alias_horizon_id")
            if name and name not in self._current:
                self._alias[name] = alias.get("horizon_id")

    def resolve(self, horizon_id: Optional[str]) -> Optional[Tuple[str, Any, str]]:
        """``(entity_type, row id, current horizon_id)``, or None when the id is
        unknown or retired."""
        seen = set()
        current = horizon_id
        while current is not None and current not in seen:
            seen.add(current)
            if current in self._current:
                entity_type, row_id = self._current[current]
                return entity_type, row_id, current
            current = self._alias.get(current)
        return None

    def register_merge(
        self, kept_horizon_id: str, merged_horizon_ids: Iterable[str]
    ) -> None:
        """After a merge, the merged ids resolve to the kept one (merge chains
        follow it)."""
        for merged in merged_horizon_ids:
            if merged == kept_horizon_id:
                continue
            self._current.pop(merged, None)
            self._alias[merged] = kept_horizon_id


NOT_RUN = "not applied: the curation step did not run"


def build_report(
    parse: CurationParse,
    merge_outcomes: Iterable[Dict[str, Any]],
    set_field_outcomes: Iterable[Dict[str, Any]],
    path: str,
) -> Dict[str, Any]:
    """The curation report published in ``exports_canonical.zip``
    (contracts/curation-file.md section 3): every operation once, in file
    order, with its outcome. Never copies ``reason``, ``author`` or the
    values of an operation, so no personal data reaches it."""
    found: Dict[str, Dict[str, Any]] = {}
    for item in list(merge_outcomes) + list(set_field_outcomes):
        if item.get("op_id") is not None:
            found[item["op_id"]] = item

    operations = []
    for entry in parse.entries:
        row = entry.safe_view()
        if entry.outcome is not None:
            row.update(
                outcome=entry.outcome, reason=entry.reason, resolved_horizon_id=None
            )
        elif entry.op_id in found:
            result = found[entry.op_id]
            row.update(
                outcome=result.get("outcome"),
                reason=result.get("reason"),
                resolved_horizon_id=result.get("resolved_horizon_id"),
            )
            if entry.op.get("op") == SET_FIELD:
                row["source_value"] = result.get("source_value")
        else:
            row.update(outcome=INVALID, reason=NOT_RUN, resolved_horizon_id=None)
        operations.append(row)

    counts = {name: 0 for name in OUTCOMES}
    for row in operations:
        if row["outcome"] in counts:
            counts[row["outcome"]] += 1
    return {
        "format_version": FORMAT_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "file": {
            "status": parse.file_status,
            "reason": parse.file_reason,
            "path": path,
            "operations": len(parse.entries),
        },
        "counts": counts,
        "operations": operations,
    }
