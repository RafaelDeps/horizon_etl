"""Field corrections of the research_hub curation, applied to the exports
(spec 046, research R1 and R5).

The database keeps the source value; this overlay changes the exported
payloads after every ``*_canonical.json`` is written and before the graphs and
marts read them. It never writes to the database, so a second run writes
nothing and a rebuild gives the same export.

The JSON paths it changes are the inventory of tasks.md T010:

* person name: root ``name`` of the five person files; every
  ``person_id``/``person_name`` and ``supervisor_id``/``supervisor_name`` pair;
  ``research_groups[].members[]`` and ``.leaders[]``;
* person campus: root ``campus`` of the five person files;
* research group campus: root of ``research_groups``; ``research_group`` of
  initiatives; ``research_groups[]`` of the person files;
* initiative campus and status: root of ``initiatives`` and ``advisorships``;
  ``initiatives[]`` of the person files;
* organization name: root of ``organizations``; ``organization`` of
  initiatives and groups; ``professional_activities[].institution_name`` when
  ``organization_id`` is set.
"""

import copy
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from src.core.logic.curation_rules import (
    CONFLICT,
    INVALID,
    MISSING_RECORD,
    SET_FIELD,
    SUPERSEDED,
    CurationIds,
    CurationParse,
    set_field_outcome,
)

PERSON_FILES = (
    "researchers_canonical.json",
    "researchers_only_canonical.json",
    "students_canonical.json",
    "null_researchers_canonical.json",
    "outside_ifes_canonical.json",
)
INITIATIVE_FILES = ("initiatives_canonical.json", "advisorships_canonical.json")
GROUP_FILE = "research_groups_canonical.json"
ORGANIZATION_FILE = "organizations_canonical.json"
ACTIVITY_FILE = "professional_activities_canonical.json"

# The file whose root records give the source value of each entity type.
SOURCE_FILE = {
    "person": "researchers_canonical.json",
    "initiative": "initiatives_canonical.json",
    "research_group": GROUP_FILE,
    "organization": ORGANIZATION_FILE,
}

# Every file the overlay may change.
FILES = PERSON_FILES + INITIATIVE_FILES + (GROUP_FILE, ORGANIZATION_FILE, ACTIVITY_FILE)

_PERSON_PAIRS = (("person_id", "person_name"), ("supervisor_id", "supervisor_name"))

Key = Tuple[str, Any, str]  # (entity_type, row id, field)


class CurationOverlay:
    def __init__(self) -> None:
        self._fix: Dict[Key, Any] = {}
        self._fix_op: Dict[Key, str] = {}
        self._entries: List[Dict[str, Any]] = []
        self._by_op: Dict[str, Dict[str, Any]] = {}
        self._source: Dict[Key, Any] = {}
        self._campus_hid: Dict[Any, str] = {}

    # --- building -----------------------------------------------------------

    @classmethod
    def build(
        cls,
        parse: CurationParse,
        id_rows: Iterable[Dict[str, Any]],
        alias_rows: Iterable[Dict[str, Any]],
        campuses: Iterable[Dict[str, Any]],
        statuses: Set[str],
    ) -> "CurationOverlay":
        overlay = cls()
        id_rows = list(id_rows)
        ids = CurationIds(id_rows, alias_rows)
        campus_by_row = {
            c.get("id"): {"id": c.get("id"), "name": c.get("name")} for c in campuses
        }
        campus_by_hid = {}
        for row in id_rows:
            if row.get("entity_type") != "campus":
                continue
            row_id = row["id"] if "id" in row else row["entity_id"]
            overlay._campus_hid[row_id] = row["horizon_id"]
            if row_id in campus_by_row:
                campus_by_hid[row["horizon_id"]] = campus_by_row[row_id]

        for op in parse.operations:
            if op["op"] != SET_FIELD:
                continue
            entry = {
                "op_id": op["op_id"],
                "op": SET_FIELD,
                "entity_type": op["entity_type"],
                "horizon_id": op["horizon_id"],
                "resolved_horizon_id": None,
                "field": op["field"],
                "outcome": None,
                "reason": None,
                "source_value": None,
                "_old": op.get("old_value"),
                "_new": op["new_value"],
                "_key": None,
            }
            overlay._entries.append(entry)
            overlay._by_op[op["op_id"]] = entry

            resolved = ids.resolve(op["horizon_id"])
            if resolved is None:
                entry["outcome"], entry["reason"] = (
                    MISSING_RECORD,
                    "unknown or retired horizon_id",
                )
                continue
            entity_type, row_id, current = resolved
            entry["resolved_horizon_id"] = current
            if entity_type != op["entity_type"]:
                entry["outcome"] = INVALID
                entry["reason"] = f"horizon_id is not a {op['entity_type']}"
                continue

            value: Any = op["new_value"]
            if op["field"] == "campus":
                if value not in campus_by_hid:
                    entry["outcome"], entry["reason"] = (
                        INVALID,
                        "new_value is not a campus id",
                    )
                    continue
                value = campus_by_hid[value]
            elif op["field"] == "status" and value not in statuses:
                entry["outcome"], entry["reason"] = (
                    INVALID,
                    "new_value is not a known status",
                )
                continue

            key = (entity_type, row_id, op["field"])
            previous = overlay._fix_op.get(key)
            if previous is not None:
                old = overlay._by_op[previous]
                old["outcome"], old["reason"] = (
                    SUPERSEDED,
                    f"superseded by {op['op_id']}",
                )
            overlay._fix[key] = value
            overlay._fix_op[key] = op["op_id"]
            entry["_key"] = key
        return overlay

    # --- applying -----------------------------------------------------------

    def apply(self, file_name: str, payload: Any) -> int:
        """Changes the payload of one export file in place; returns how many
        values changed."""
        if not self._fix or not isinstance(payload, list):
            return 0
        changes = 0
        if file_name in PERSON_FILES:
            for item in _dicts(payload):
                changes += self._root(file_name, "person", item, ("name", "campus"))
                for nested in _dicts(item.get("initiatives")):
                    changes += self._nested("initiative", nested, ("status", "campus"))
                for nested in _dicts(item.get("research_groups")):
                    changes += self._nested("research_group", nested, ("campus",))
        elif file_name in INITIATIVE_FILES:
            for item in _dicts(payload):
                changes += self._root(
                    file_name, "initiative", item, ("status", "campus")
                )
                changes += self._nested(
                    "organization", item.get("organization"), ("name",)
                )
                changes += self._nested(
                    "research_group", item.get("research_group"), ("campus",)
                )
        elif file_name == GROUP_FILE:
            for item in _dicts(payload):
                changes += self._root(file_name, "research_group", item, ("campus",))
                changes += self._nested(
                    "organization", item.get("organization"), ("name",)
                )
                for key in ("members", "leaders"):
                    for member in _dicts(item.get(key)):
                        changes += self._nested("person", member, ("name",))
        elif file_name == ORGANIZATION_FILE:
            for item in _dicts(payload):
                changes += self._root(file_name, "organization", item, ("name",))
        elif file_name == ACTIVITY_FILE:
            for item in _dicts(payload):
                key = ("organization", item.get("organization_id"), "name")
                if item.get("organization_id") is not None and key in self._fix:
                    changes += _set(item, "institution_name", self._fix[key])
        else:
            return 0
        changes += self._person_pairs(payload)
        return changes

    def _root(
        self, file_name: str, entity_type: str, item: dict, fields: Tuple[str, ...]
    ) -> int:
        changes = 0
        for field in fields:
            key = (entity_type, item.get("id"), field)
            if key not in self._fix:
                continue
            if file_name == SOURCE_FILE[entity_type] and key not in self._source:
                self._source[key] = self._source_value(field, item.get(field))
            changes += _set(item, field, self._fix[key])
        return changes

    def _nested(self, entity_type: str, item: Any, fields: Tuple[str, ...]) -> int:
        if not isinstance(item, dict):
            return 0
        changes = 0
        for field in fields:
            key = (entity_type, item.get("id"), field)
            if key in self._fix:
                changes += _set(item, field, self._fix[key])
        return changes

    def _person_pairs(self, node: Any) -> int:
        changes = 0
        if isinstance(node, dict):
            for id_key, name_key in _PERSON_PAIRS:
                if id_key in node and name_key in node:
                    key = ("person", node[id_key], "name")
                    if key in self._fix:
                        changes += _set(node, name_key, self._fix[key])
            for value in node.values():
                if isinstance(value, (dict, list)):
                    changes += self._person_pairs(value)
        elif isinstance(node, list):
            for value in node:
                if isinstance(value, (dict, list)):
                    changes += self._person_pairs(value)
        return changes

    def _source_value(self, field: str, value: Any) -> Optional[str]:
        if field == "campus":
            if isinstance(value, dict):
                return self._campus_hid.get(value.get("id"))
            return None
        return value

    # --- outcomes -----------------------------------------------------------

    def outcomes(self) -> List[Dict[str, Any]]:
        """One outcome per valid ``set_field`` operation, in application order."""
        result = []
        for entry in self._entries:
            out = {k: v for k, v in entry.items() if not k.startswith("_")}
            if out["outcome"] is None:
                key = entry["_key"]
                if key not in self._source:
                    out["outcome"], out["reason"] = MISSING_RECORD, "not in the export"
                else:
                    source = self._source[key]
                    out["source_value"] = source
                    out["outcome"] = set_field_outcome(
                        source, entry["_old"], entry["_new"]
                    )
                    if out["outcome"] == CONFLICT:
                        out["reason"] = "source changed after the correction"
            result.append(out)
        return result


def _dicts(value: Any) -> List[dict]:
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    return []


def _set(item: dict, key: str, value: Any) -> int:
    if item.get(key) == value:
        return 0
    item[key] = copy.deepcopy(value)
    return 1
