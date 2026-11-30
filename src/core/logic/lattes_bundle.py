"""The Lattes API bundle stored in ``cache/lattes_api/<id16>`` (spec 043).

One UTF-8 JSON file per curriculum, written only when every request of the
download succeeded, and moved into place in one step. Pure file helpers plus
the validity check that replaces the old page-title check
(``is_curriculum_page``, research R4). No adapter imports.
"""

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

from src.core.ports.lattes_source import BUNDLE_FORMAT, SECTION_NAMES, LattesBundle

_HTML_START = re.compile(r"^\s*(<!doctype\s+html|<html)", re.IGNORECASE)


def looks_like_html(text: str) -> bool:
    return bool(_HTML_START.match(text or ""))


def bundle_to_dict(bundle: LattesBundle) -> Dict[str, Any]:
    return {
        "format": BUNDLE_FORMAT,
        "lattes_id": bundle.lattes_id,
        "downloaded_at": bundle.downloaded_at,
        "source": bundle.source,
        "estrutura": bundle.estrutura,
        "sections": {name: bundle.sections.get(name, "") for name in SECTION_NAMES},
        "status": dict(bundle.status),
    }


def bundle_from_dict(data: Dict[str, Any]) -> LattesBundle:
    return LattesBundle(
        lattes_id=str(data.get("lattes_id", "")),
        downloaded_at=str(data.get("downloaded_at", "")),
        estrutura=data.get("estrutura") or {},
        sections=dict(data.get("sections") or {}),
        source=str(data.get("source", "")),
        status=dict(data.get("status") or {}),
    )


def write_bundle(directory: str, bundle: LattesBundle) -> Path:
    """Writes ``<directory>/<id16>`` through a temporary file in the same
    folder and ``os.replace``, so a reader never sees a partial bundle."""
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / bundle.lattes_id
    temporary = folder / f".{bundle.lattes_id}.tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(bundle_to_dict(bundle), handle, ensure_ascii=False)
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()
    return target


def read_bundle(path) -> LattesBundle:
    """Reads a stored bundle. Raises ``ValueError`` when the file is not a
    complete bundle of this format."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise ValueError(f"not a Lattes bundle: {exc.__class__.__name__}") from exc
    if not isinstance(data, dict) or data.get("format") != BUNDLE_FORMAT:
        raise ValueError("not a Lattes bundle: unknown format")
    return bundle_from_dict(data)


def curriculum_document(bundle: LattesBundle) -> Optional[Dict[str, Any]]:
    """The parsed ``cvdoc`` of the bundle, or None when it is missing."""
    raw = (bundle.estrutura or {}).get("cvdoc")
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return None
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def is_valid_bundle(bundle: LattesBundle, lattes_id: str) -> bool:
    if bundle.lattes_id != lattes_id:
        return False
    cvdoc = curriculum_document(bundle)
    if cvdoc is None or cvdoc.get("NUMERO-IDENTIFICADOR") != lattes_id:
        return False
    name = (cvdoc.get("DADOS-GERAIS") or {}).get("NOME-COMPLETO")
    if not isinstance(name, str) or not name.strip():
        return False
    sections = bundle.sections
    if any(name not in sections for name in SECTION_NAMES):
        return False
    texts = [sections[name] for name in SECTION_NAMES]
    if any(not isinstance(text, str) or looks_like_html(text) for text in texts):
        return False
    return any(text.strip() for text in texts)


def is_curriculum_bundle(path, lattes_id: str) -> bool:
    """True only for a complete bundle of exactly this curriculum (research R4):
    right format and id, the owner's name present, all eight sections there,
    no HTML page in a section, and some content."""
    try:
        bundle = read_bundle(path)
    except ValueError:
        return False
    return is_valid_bundle(bundle, lattes_id)


_NAME_CLEAN = re.compile(r"[^\w\s-]")
_NAME_DASH = re.compile(r"[-\s]+")


def lattes_json_file_name(index: int, name: str, lattes_id: str) -> str:
    """``{index:02d}_{Sanitized-Name}_{id16}.json``, the scriptLattes rule, so
    ``source_file`` values stay the same (research R6)."""
    clean = _NAME_DASH.sub("-", _NAME_CLEAN.sub("", (name or "").strip()))
    return f"{index:02d}_{clean}_{lattes_id}.json"
