"""Curated redirect: merged records stay joined from the ingestion on (spec 047).

A curation ``merge`` (spec 046) deletes the merged record. On the next run its
source documents are processed again and the ingestion would create the record
again. The redirect maps each merged identity to the kept record, so every
call site that can create a person, an organization or a research group
resolves a merged identity to the kept record instead.

The merged identity is the ``horizon_id`` the record would get, computed from
its source data with the rules of ``horizon_identity``. The kept record is
found through the ids stored by the last run. This module is pure: the caller
gives the parsed file, the stored rows and a ``row_exists`` check.

Contract: specs/047-curation-merge-idempotent/contracts/curation-redirect.md.
"""

import re
from typing import Any, Callable, Dict, Iterable, List, Optional

from src.core.logic.curation_rules import MERGE, MERGE_TYPES, CurationIds, CurationParse
from src.core.logic.horizon_identity import cnpq_group_id_from_url, hash12, slug

RowExists = Callable[[str, Any], bool]

_LATTES_ID = re.compile(r"^\d{16}$")


def _blank(name: Any) -> bool:
    return not isinstance(name, str) or not name.strip()


def person_candidates(name: Any, lattes_id: Any = None) -> List[str]:
    """The ids a person would get from its name and, when given, its Lattes id
    (``horizon_identity.person_decision``)."""
    if _blank(name):
        return []
    candidates = [f"person:h:{hash12(name)}"]
    lattes = str(lattes_id).strip() if lattes_id is not None else ""
    if _LATTES_ID.match(lattes):
        candidates.append(f"person:lattes:{lattes}")
    return candidates


def organization_candidates(name: Any) -> List[str]:
    """The id an organization would get (``reference_decision``)."""
    if _blank(name):
        return []
    return [f"organization:{slug(name)}"]


def research_group_candidates(name: Any, cnpq_url: Any = None) -> List[str]:
    """The ids a research group would get from its name and, when given, its
    CNPq mirror URL (``research_group_decision``)."""
    if _blank(name):
        return []
    candidates = [f"group:sigpesq:h:{hash12(name)}"]
    cnpq = cnpq_group_id_from_url(cnpq_url)
    if cnpq:
        candidates.append(f"group:cnpq:{cnpq}")
    return candidates


class CurationRedirect:
    """Merged identity -> kept row, per entity type."""

    def __init__(self, entries: Optional[Dict[str, Dict[str, Any]]] = None):
        self._entries: Dict[str, Dict[str, Any]] = {t: {} for t in MERGE_TYPES}
        for entity_type, mapping in (entries or {}).items():
            self._entries.setdefault(entity_type, {}).update(mapping)
        self._used: Dict[str, int] = {t: 0 for t in self._entries}

    @classmethod
    def build(
        cls,
        parse: CurationParse,
        id_rows: Iterable[Dict[str, Any]],
        alias_rows: Iterable[Dict[str, Any]],
        row_exists: RowExists,
    ) -> "CurationRedirect":
        """Entries for the valid merges of ``parse`` (data-model.md section 1).
        Never raises: a merge that cannot be resolved gets no entry."""
        try:
            alias_rows = list(alias_rows)
            ids = CurationIds(list(id_rows), alias_rows)
        except Exception:
            return cls()
        merged_of: Dict[str, Dict[str, str]] = {t: {} for t in MERGE_TYPES}
        keep_of: Dict[str, Dict[str, str]] = {t: {} for t in MERGE_TYPES}
        for op in parse.operations:
            if op.get("op") != MERGE or op.get("entity_type") not in MERGE_TYPES:
                continue
            entity_type = op["entity_type"]
            keep = ids.resolve(op.get("keep_horizon_id"))
            if keep is None or keep[0] != entity_type:
                continue
            keep_hid = keep[2]
            merged = [m for m in op.get("merged_horizon_ids") or [] if m != keep_hid]
            for merged_hid in merged:
                merged_of[entity_type][merged_hid] = keep_hid
                # A record merged earlier into this one follows it (chains).
                for name, target in list(merged_of[entity_type].items()):
                    if target == merged_hid:
                        merged_of[entity_type][name] = keep_hid
            keep_of[entity_type][keep_hid] = keep_hid
            ids.register_merge(keep_hid, merged)

        entries: Dict[str, Dict[str, Any]] = {t: {} for t in MERGE_TYPES}
        for entity_type, mapping in merged_of.items():
            for merged_hid, keep_hid in mapping.items():
                if merged_hid == keep_hid:
                    continue
                kept = ids.resolve(keep_hid)
                if kept is None or kept[0] != entity_type:
                    continue
                try:
                    if not row_exists(entity_type, kept[1]):
                        continue
                except Exception:
                    continue
                entries[entity_type][merged_hid] = kept[1]
        # An alias whose target is a merged id is that merged record too.
        for alias in alias_rows:
            name, target = alias.get("alias_horizon_id"), alias.get("horizon_id")
            for mapping in entries.values():
                if target in mapping and name and name not in mapping:
                    mapping[name] = mapping[target]
        return cls(entries)

    def lookup(self, entity_type: Any, candidate_ids: Any) -> Optional[Any]:
        """The kept row of the first candidate that is a merged identity, or
        None. Never raises."""
        mapping = (
            self._entries.get(entity_type) if isinstance(entity_type, str) else None
        )
        if not mapping or not isinstance(candidate_ids, (list, tuple)):
            return None
        for candidate in candidate_ids:
            if isinstance(candidate, str) and candidate in mapping:
                self._used[entity_type] = self._used.get(entity_type, 0) + 1
                return mapping[candidate]
        return None

    def counts(self) -> Dict[str, Dict[str, int]]:
        return {
            t: {"entries": len(self._entries.get(t, {})), "used": self._used.get(t, 0)}
            for t in MERGE_TYPES
        }


_ACTIVE: Optional[CurationRedirect] = None


def set_active_redirect(redirect: Optional[CurationRedirect]) -> None:
    """Makes ``redirect`` the one the call sites of this process consult."""
    global _ACTIVE
    _ACTIVE = redirect


def active_redirect() -> CurationRedirect:
    """The redirect of this process; an empty one when none was set."""
    global _ACTIVE
    if _ACTIVE is None:
        _ACTIVE = CurationRedirect()
    return _ACTIVE


def clear_active_redirect() -> None:
    set_active_redirect(None)
