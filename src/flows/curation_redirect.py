"""Loads the curated redirect of spec 047 for an ingestion phase.

Reads the curation file and the ids stored by the last run once per process,
and makes the result the redirect that the ingestion call sites consult. It
never raises: any problem gives an empty redirect, so the ingestion runs as
before and ``apply_curation`` still does the merges.

Contract: specs/047-curation-merge-idempotent/contracts/curation-redirect.md
sections 2 and 5.
"""

import functools
import os
import sqlite3
from contextlib import closing
from typing import Dict, Optional, Tuple

from loguru import logger

from src.adapters.database.horizon_id_store import (
    SqliteHorizonIdStore,
    sqlite_path_from_url,
)
from src.core.logic.curation_redirect import (
    CurationRedirect,
    active_redirect,
    set_active_redirect,
)
from src.core.logic.curation_rules import MERGE_TYPES, parse_curations
from src.flows.maintenance.apply_curation import CURATION_PATH

# The table that holds the row of each mergeable entity type.
_TABLES = {
    "person": "persons",
    "organization": "organizations",
    "research_group": "research_groups",
}

_CACHE: Dict[Tuple[str, str], CurationRedirect] = {}


def _read_text(path: str) -> Optional[str]:
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _default_db_path() -> str:
    return sqlite_path_from_url(os.getenv("DATABASE_URL"))


def _build(db_path: str, curation_path: str) -> CurationRedirect:
    parse = parse_curations(_read_text(curation_path))
    if not parse.operations:
        return CurationRedirect()
    if not os.path.exists(db_path):
        return CurationRedirect()
    store = SqliteHorizonIdStore(db_path)
    id_rows = store.current_ids()
    alias_rows = store.current_aliases()
    with closing(sqlite3.connect(db_path)) as con:

        def row_exists(entity_type: str, row_id) -> bool:
            table = _TABLES.get(entity_type)
            if table is None:
                return False
            found = con.execute(
                f"SELECT 1 FROM {table} WHERE id = ?", (row_id,)
            ).fetchone()
            return found is not None

        return CurationRedirect.build(parse, id_rows, alias_rows, row_exists)


def load_curation_redirect(
    db_path: Optional[str] = None, curation_path: str = CURATION_PATH
) -> CurationRedirect:
    """The redirect for this database and curation file, cached per process.
    Never raises."""
    db_path = db_path or _default_db_path()
    key = (db_path, curation_path)
    if key in _CACHE:
        return _CACHE[key]
    try:
        redirect = _build(db_path, curation_path)
    except Exception as exc:  # never stops an ingestion phase (FR-011)
        logger.warning(
            "Curation redirect not built ({}): merges are applied by "
            "apply_curation only",
            type(exc).__name__,
        )
        redirect = CurationRedirect()
    _CACHE[key] = redirect
    return redirect


def activate_curation_redirect(
    db_path: Optional[str] = None, curation_path: str = CURATION_PATH
) -> CurationRedirect:
    """Loads the redirect and makes it the one this process consults."""
    redirect = load_curation_redirect(db_path, curation_path)
    set_active_redirect(redirect)
    return redirect


def log_curation_redirect_counts(phase: str) -> None:
    """One line with the counts of the active redirect; no names (FR-012)."""
    try:
        counts = active_redirect().counts()
        parts = "; ".join(
            f"{t} entries={counts[t]['entries']} used={counts[t]['used']}"
            for t in MERGE_TYPES
        )
        logger.info("curation redirect [{}]: {}", phase, parts)
    except Exception as exc:
        logger.warning("curation redirect counts unavailable ({})", type(exc).__name__)


def with_curation_redirect(phase: str):
    """Decorates an ingestion flow function: the redirect is active while it
    runs and its counts are logged when it ends (contract section 5). Put it
    under ``@flow``; it keeps the wrapped function's signature."""

    def decorate(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            activate_curation_redirect()
            try:
                return func(*args, **kwargs)
            finally:
                log_curation_redirect_counts(phase)

        return wrapper

    return decorate
