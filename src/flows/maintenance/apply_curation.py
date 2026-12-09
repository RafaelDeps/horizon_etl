"""Weekly phase ``apply_curation`` (spec 046).

Applies the ``merge`` operations of the research_hub curation file
(``data/curation/horizon_curations.json``) to the database, after
``linkedin_links`` and before ``assign_horizon_ids``, so the next phase keeps
the ids the curator chose and publishes the merged ids as aliases (research
R2, R3). The ``set_field`` operations are applied later, by the export
(research R1, R5).

The file is a source of the run: this phase only reads it. A missing or bad
file, or a bad operation, is reported and never fails the run (research R9).
"""

import os
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from prefect import flow, get_run_logger
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

load_dotenv()

from src.adapters.database.document_item_store import repoint_person_links  # noqa: E402
from src.adapters.database.horizon_id_store import (  # noqa: E402
    SqliteHorizonIdStore,
    sqlite_path_from_url,
)
from src.adapters.database.linkedin_link_store import (  # noqa: E402
    repoint_linkedin_link,
)
from src.core.logic.atomic_io import atomic_write_json  # noqa: E402
from src.core.logic.curation_merge import (  # noqa: E402
    apply_curation_merges,
    merge_outcome_counts,
)
from src.core.logic.curation_rules import (  # noqa: E402
    MERGE,
    CurationIds,
    parse_curations,
)
from src.core.logic.horizon_id_assigner import HorizonIdAssigner  # noqa: E402
from src.db.migrations import run_migrations  # noqa: E402
from src.notifications.telegram import telegram_flow_state_handlers  # noqa: E402

CURATION_PATH = "data/curation/horizon_curations.json"
MERGE_OUTCOMES_PATH = "data/reports/curation_merge_outcomes.json"


def _run_migrations(database_url: str) -> None:
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            run_migrations(session)
    finally:
        engine.dispose()


def _read_text(path: str) -> Optional[str]:
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _current_ids(db_path: str) -> CurationIds:
    """The ids ``assign_horizon_ids`` is about to write, derived in memory
    from the current database and the id history (research R4). Writes
    nothing."""
    store = SqliteHorizonIdStore(db_path)
    assigner = HorizonIdAssigner(store)
    history = store.load_history()
    decisions, _ = assigner.derive(history.get("merges"))
    aliases, _ = assigner.reconcile(decisions, history)
    rows = [
        {
            "entity_type": d.entity_type,
            "entity_id": d.entity_id,
            "horizon_id": d.horizon_id,
        }
        for d in decisions
    ]
    return CurationIds(rows, aliases)


def apply_curation(
    curation_path: str = CURATION_PATH,
    database_url: Optional[str] = None,
    outcomes_path: str = MERGE_OUTCOMES_PATH,
) -> Dict[str, Any]:
    database_url = database_url or os.getenv("DATABASE_URL", "sqlite:///db/horizon.db")
    parse = parse_curations(_read_text(curation_path))
    outcomes = []
    error = None
    try:
        if any(op["op"] == MERGE for op in parse.operations):
            _run_migrations(database_url)
            db_path = sqlite_path_from_url(database_url)
            ids = _current_ids(db_path)
            outcomes = apply_curation_merges(
                db_path,
                parse,
                ids,
                person_hooks=[repoint_person_links, repoint_linkedin_link],
            )
    except Exception as exc:  # the curation never fails the run (R9)
        error = type(exc).__name__
        outcomes = []

    report = {
        "file": {"status": parse.file_status, "reason": parse.file_reason},
        "operations": outcomes,
    }
    os.makedirs(os.path.dirname(outcomes_path) or ".", exist_ok=True)
    atomic_write_json(outcomes_path, report)
    return {
        "file_status": parse.file_status,
        "counts": merge_outcome_counts(outcomes),
        "error": error,
    }


@flow(name="Apply Curation", **telegram_flow_state_handlers())
def apply_curation_flow(
    curation_path: str = CURATION_PATH,
    database_url: Optional[str] = None,
    outcomes_path: str = MERGE_OUTCOMES_PATH,
) -> dict:
    logger = get_run_logger()
    result = apply_curation(curation_path, database_url, outcomes_path)
    if result["error"]:
        logger.warning(
            "Curation: merges skipped after an error ({})".format(result["error"])
        )
    logger.info(
        "Curation: file {}, merges {}".format(
            result["file_status"], result["counts"] or "none"
        )
    )
    return result
