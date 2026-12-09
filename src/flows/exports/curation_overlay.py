"""Export step of spec 046: applies the field corrections of the research_hub
curation file to the exported files.

Runs inside ``export_canonical_data_flow`` after every ``*_canonical.json`` is
written and before the graphs and marts read them. It rewrites only the files
it changed (same format as ``JsonSink``) and never touches the database. Any
problem is logged and the export goes on as it was (research R9).
"""

import json
import os
from typing import Any, Dict, Iterable, Optional

from loguru import logger

from src.core.logic.atomic_io import atomic_write_json
from src.core.logic.curation_overlay import FILES, CurationOverlay
from src.core.logic.curation_rules import build_report, parse_curations

CURATION_PATH = "data/curation/horizon_curations.json"
SET_FIELD_OUTCOMES_PATH = "data/reports/curation_set_field_outcomes.json"


def _read_text(path: str) -> Optional[str]:
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _read_json(path: str) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _statuses(output_dir: str) -> set:
    path = os.path.join(output_dir, "initiatives_canonical.json")
    try:
        return {
            i.get("status")
            for i in _read_json(path)
            if isinstance(i, dict) and i.get("status")
        }
    except (OSError, ValueError, TypeError):
        return set()


def _campuses(output_dir: str) -> list:
    path = os.path.join(output_dir, "campuses_canonical.json")
    try:
        data = _read_json(path)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def apply_curation_overlay(
    output_dir: str,
    curation_path: str,
    id_rows: Iterable[Dict[str, Any]],
    alias_rows: Iterable[Dict[str, Any]],
    outcomes_path: str = SET_FIELD_OUTCOMES_PATH,
) -> Dict[str, Any]:
    """Applies the valid ``set_field`` operations to the export files of
    ``output_dir`` and writes their outcomes. Returns a small summary."""
    parse = parse_curations(_read_text(curation_path))
    overlay = CurationOverlay.build(
        parse, id_rows, alias_rows, _campuses(output_dir), _statuses(output_dir)
    )
    changed_files = 0
    changed_values = 0
    for name in FILES:
        path = os.path.join(output_dir, name)
        if not os.path.exists(path):
            continue
        try:
            payload = _read_json(path)
        except (OSError, ValueError) as exc:
            logger.warning("Curation overlay skipped {}: {}", name, type(exc).__name__)
            continue
        changes = overlay.apply(name, payload)
        if changes:
            atomic_write_json(path, payload)
            changed_files += 1
            changed_values += changes

    report = {
        "file": {"status": parse.file_status, "reason": parse.file_reason},
        "operations": overlay.outcomes(),
    }
    os.makedirs(os.path.dirname(outcomes_path) or ".", exist_ok=True)
    atomic_write_json(outcomes_path, report)
    logger.info(
        "Curation overlay: file {}, {} set_field operations, {} values in {} files",
        parse.file_status,
        len(report["operations"]),
        changed_values,
        changed_files,
    )
    return {
        "file_status": parse.file_status,
        "changed_files": changed_files,
        "changed_values": changed_values,
    }


REPORT_NAME = "curation_report.json"
MERGE_OUTCOMES_PATH = "data/reports/curation_merge_outcomes.json"


def _partial_outcomes(path: str) -> list:
    try:
        data = _read_json(path)
    except (OSError, ValueError):
        return []
    operations = data.get("operations") if isinstance(data, dict) else None
    return operations if isinstance(operations, list) else []


def write_curation_report(
    output_dir: str,
    curation_path: str = CURATION_PATH,
    merge_outcomes_path: str = MERGE_OUTCOMES_PATH,
    set_field_outcomes_path: str = SET_FIELD_OUTCOMES_PATH,
) -> str:
    """Writes ``curation_report.json`` in ``output_dir`` (it goes into
    ``exports_canonical.zip``): the merge outcomes of the ``apply_curation``
    phase and the field outcomes of the export overlay, for every operation
    of the curation file."""
    report = build_report(
        parse_curations(_read_text(curation_path)),
        _partial_outcomes(merge_outcomes_path),
        _partial_outcomes(set_field_outcomes_path),
        curation_path,
    )
    path = os.path.join(output_dir, REPORT_NAME)
    atomic_write_json(path, report)
    counts = report["counts"]
    logger.info(
        "Curation report: file {}, {} operations, counts {}",
        report["file"]["status"],
        report["file"]["operations"],
        counts,
    )
    return path
