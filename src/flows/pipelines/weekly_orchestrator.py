"""Process-isolated weekly pipeline orchestrator.

Each phase runs in its OWN `python app.py <cmd>` subprocess. This exists
because a single-process weekly run segfaulted: the CNPq/Lattes phases churn
native browser code (Playwright/Selenium), and heap corruption there crashed
a later native SQLite call in the Lattes ingest — taking the whole run (and
the export/anonymize steps) down with it.

Isolation gives each phase clean native + SQLite state, so one phase crashing
(segfault, timeout, exception) no longer aborts the others. The exports still
run and publish whatever the sources produced, while a failure in any
*critical* phase (sources missing, export, or LGPD anonymization) still makes
the overall run exit non-zero so CI and Telegram surface it — instead of the
old fail-open behavior that reported success on partial data.

Every phase that WRITES to the database is driven through `app.py`, never
`python -m ...`, because the LGPD `before_flush` anonymization hook is
installed at app.py import time; a phase that bypassed it would write raw
PII to the database.

The docentes/OpenAlex analytics phases are the one exception: they are
read-only with respect to the database (they only read Lattes CV JSON,
canonical export JSON and the OpenAlex API, and write JSON reports), so they
run as `python -m src.scripts.<x>` modules. Not touching the DB, they have
no PII-write path and don't need the app.py hook. They run AFTER
`export_canonical` (a couple need `researchers_canonical.json` /
`openalex_citacoes.json` produced upstream) and are all non-critical, so a
missing optional manual input (bolsistas, projetos, corpo docente) degrades
gracefully without failing the weekly run.
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from typing import Optional

from loguru import logger

from src.adapters.database.sqlite_settings import finalize_sqlite_database
from src.flows.portal_stops import (
    clear_portal_stops,
    read_access_check_retries,
    read_portal_stops,
)

# (name, argv tail, timeout seconds, critical, mode)
#   mode "app"    -> `python app.py <argv...>`      (DB-writing phases; LGPD hook active)
#   mode "module" -> `python -m <module>`           (read-only docentes/OpenAlex reports)
# Order is load-bearing: SigPesq -> CNPq -> Lattes -> extract_project_files ->
# enrich_projects -> exports -> docentes -> LGPD.
# extract_project_files (PDF download + Mistral) runs immediately before
# enrich_projects so freshly extracted PJ document files feed it. It's slow and
# costs per document, but is non-critical for the same reason enrich_projects is —
# a portal or API problem must not sink the whole run.
# enrich_projects runs after both project sources so PJ document files can match
# initiatives by SigPesq code or Lattes title; it must precede export_canonical.
# The docentes block runs after export_canonical (needs researchers_canonical.json /
# openalex_citacoes.json produced upstream) and is ordered internally so each report's
# inputs exist: fetch_openalex -> rank -> {maturity, venues, impacto, ppp}.
_PHASES = [
    ("sigpesq", ["sigpesq"], 3600, True, "app"),
    ("cnpq", ["cnpq_sync"], 10800, False, "app"),
    ("lattes_download", ["lattes_download"], 5400, False, "app"),
    ("lattes_projects", ["ingest_lattes_projects"], 3600, False, "app"),
    # 3600s, not 1800s: measured runs sit at 1350-1741s against the old 1800s
    # ceiling -- one of them cleared it by 59 seconds. The phase walks 112 Lattes
    # CVs sequentially, so the margin shrinks as the institute grows, and a
    # slower machine already times out. Raising the ceiling buys room; the real
    # fix is to parallelise the loop (see docs/backlog.md TD-007).
    ("lattes_advisorships", ["lattes_advisorships"], 3600, False, "app"),
    (
        "extract_project_files",
        ["extract_project_files"],
        7200,
        False,
        "app",
    ),
    ("enrich_projects", ["enrich_projects"], 900, False, "app"),
    # After every source phase (spec 021): parent projects span all their
    # advisorships, SigPesq and Lattes, so a rebuild and an incremental run of
    # the same inputs give the same parents.
    (
        "recalculate_parent_projects",
        ["recalculate_parent_projects"],
        900,
        False,
        "app",
    ),
    # consolidate_duplicates merges the observed same-person pairs after all
    # source phases loaded and before export_canonical, so the canonical export
    # and downstream marts see exactly one record per person (contract R6-R14).
    ("consolidate_duplicates", ["consolidate_duplicates"], 900, False, "app"),
    # linkedin_links (spec 037) stores the LinkedIn link of the persons named
    # in the maintainer's local list: after the persons are merged, so a name
    # is compared with the final persons, and before the ids and the export.
    # Without the list (GitHub Actions) it does nothing; never critical.
    ("linkedin_links", ["linkedin_links"], 300, False, "app"),
    # apply_curation (spec 046) applies the merges of the research_hub
    # curation file: after the automatic merges, so the kept record is final,
    # and before assign_horizon_ids, which keeps the curator's id and
    # publishes the merged ids as aliases. The field corrections are applied
    # by export_canonical. Never critical: a bad file only skips the merges.
    ("apply_curation", ["apply_curation"], 600, False, "app"),
    # assign_horizon_ids (spec 020) runs on the final, consolidated state, so
    # every exported entity gets its permanent id; it must precede
    # export_canonical, which publishes the ids. Non-critical: without it the
    # export only lacks the new id files.
    ("assign_horizon_ids", ["assign_horizon_ids"], 900, False, "app"),
    ("export_canonical", ["export_canonical"], 1800, True, "app"),
    ("knowledge_areas_mart", ["ka_mart"], 900, False, "app"),
    ("initiatives_analytics_mart", ["analytics_mart"], 900, False, "app"),
    ("people_relationship_graph", ["people_graph"], 1800, False, "app"),
    # Spec 029: the archive is built from the files the phases above wrote, so
    # it holds the current marts and graph. Critical, but only run when they
    # all passed (_ARCHIVE_GATE): a skipped build leaves the checked-out
    # archive untouched, so nothing is published and the run stays usable.
    ("zip_exports", ["zip_exports"], 900, True, "app"),
    # Spec 038: exports_parquet.zip, built from the JSON archive just written so
    # both come from the same run. Non-critical: a failure keeps the previous
    # Parquet archive; run only when zip_exports built the JSON archive.
    ("parquet_archive", ["parquet_archive"], 900, False, "app"),
    # --- docentes / OpenAlex analytics (read-only wrt DB; run as modules) ---
    (
        "openalex_citations",
        ["src.scripts.fetch_openalex_citations"],
        3600,
        False,
        "module",
    ),
    (
        "rank_docentes_impact",
        ["src.scripts.rank_docentes_impact"],
        600,
        False,
        "module",
    ),
    ("analyze_maturity", ["src.scripts.analyze_maturity"], 900, False, "module"),
    ("analyze_venues", ["src.scripts.analyze_venues"], 1800, False, "module"),
    (
        "impacto_dashboard",
        ["src.scripts.generate_impacto_dashboard"],
        900,
        False,
        "module",
    ),
    (
        "ppp_edital_report",
        ["src.scripts.generate_ppp_edital_report"],
        900,
        False,
        "module",
    ),
    ("anonymize_backfill", ["anonymize_backfill"], 1800, True, "app"),
]


# Spec 029: phases whose failure keeps the archive from being built, besides
# any earlier critical phase.
_ARCHIVE_GATE = (
    "export_canonical",
    "knowledge_areas_mart",
    "initiatives_analytics_mart",
    "people_relationship_graph",
)
SKIPPED = "skipped"

# Spec 040: the phase results of the last weekly, read by the Slack notice of
# the GitHub Actions workflow (src/scripts/notify_slack.py).
PHASE_SUMMARY_PATH = "data/reports/weekly_phase_summary.json"


def _write_phase_summary(results: list, path: str) -> None:
    """Writes the phase results as JSON; a write error is only a warning."""
    failed = [r for r in results if not r["ok"]]
    summary = {
        "phases": [
            {
                "name": r["name"],
                "ok": bool(r["ok"]),
                "critical": bool(r["critical"]),
                "rc": r["rc"],
            }
            for r in results
        ],
        "critical_failed": [r["name"] for r in failed if r["critical"]],
        "failed": [r["name"] for r in failed],
    }
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)
    except OSError as exc:
        logger.warning("Weekly phase summary not written: {}", exc)


def _archive_blockers(results) -> list:
    """Names of the earlier phases that stop the archive from being built."""
    return [
        r["name"]
        for r in results
        if not r["ok"] and (r["critical"] or r["name"] in _ARCHIVE_GATE)
    ]


def _describe_rc(rc: Optional[int]) -> str:
    if rc == SKIPPED:
        return "skipped"
    if rc is None:
        return "timeout"
    if rc < 0:
        return f"killed by signal {-rc}"
    if rc > 128:
        return f"killed by signal {rc - 128}"  # shell convention (139 = SIGSEGV)
    return f"exit {rc}"


def _run_phase(name, argv_tail, timeout, campus, output_dir, mode="app"):
    if mode == "module":
        # Read-only report modules — run directly, no app.py LGPD hook needed.
        argv = [sys.executable, "-m", *argv_tail]
    else:
        argv = [sys.executable, "app.py", *argv_tail]
        # Pass positional args only where app.py expects them. app.py
        # `export_canonical` and `ka_mart` read campus as sys.argv[3]; forward it
        # so a WEEKLY_CAMPUS-scoped run filters those exports (e.g. campuses ->
        # only that campus) instead of exporting the full dataset.
        if argv_tail[0] == "cnpq_sync" and campus:
            argv.append(campus)
        elif argv_tail[0] == "export_canonical":
            argv.append(output_dir)
            if campus:
                argv.append(campus)
        elif argv_tail[0] in ("zip_exports", "parquet_archive"):
            argv.append(output_dir)
    logger.info("▶ phase '{}': {}", name, " ".join(argv[1:]))
    rc = _run_phase_subprocess(argv, timeout, name)
    log = logger.info if rc == 0 else logger.error
    log("phase '{}' finished: {}", name, _describe_rc(rc))
    return {
        "name": name,
        "ok": rc == 0,
        "rc": rc,
        "critical": bool(argv_tail and _critical(name)),
    }


def _run_phase_subprocess(argv, timeout, name):
    """Runs a phase subprocess, retrying once when it dies by signal.

    A signal death (rc < 0) on non-critical phases is usually a transient native
    crash (e.g. a SIGSEGV in a C extension) rather than a deterministic logic
    error. Retrying once lets the run self-heal so a flaky native crash does not
    leave a red phase when the next attempt would succeed. Regular exit codes
    (rc >= 0) and timeouts are never retried, so real failures are not masked.
    """
    max_attempts = 2
    for attempt in range(1, max_attempts + 1):
        try:
            proc = subprocess.run(argv, timeout=timeout)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            logger.error("phase '{}' timed out after {}s", name, timeout)
            return None
        is_signal_death = rc is not None and rc < 0
        if is_signal_death and attempt < max_attempts:
            logger.warning(
                "phase '{}' {} — retrying once",
                name,
                _describe_rc(rc),
            )
            continue
        return rc
    return rc


def _critical(name):
    for n, _a, _t, crit, _m in _PHASES:
        if n == name:
            return crit
    return False


_STOP_REASONS = {
    "failures_in_a_row": (
        "failures_in_a_row, limit {limit}",
        "{limit} falhas seguidas",
    ),
    "time_budget": ("time_budget, {minutes:g} min", "limite de {minutes:g} min"),
}


def _portal_stop_lines(stops: dict, portuguese: bool = False) -> list:
    """One line per portal given up in this weekly (spec 024)."""
    lines = []
    for source, entry in sorted(stops.items()):
        try:
            counts = entry.get("counts") or {}
            english, pt = _STOP_REASONS.get(
                entry.get("reason"), ("{reason}", "{reason}")
            )
            values = {
                "limit": entry.get("limit"),
                "minutes": (entry.get("budget_s") or 0) / 60,
                "reason": entry.get("reason"),
            }
            after = round(entry.get("elapsed_s") or 0)
            stored = counts.get("reused", 0) + counts.get("reused_after_failure", 0)
            if portuguese:
                lines.append(
                    f"⚠️ {source}: portal abandonado ({pt.format(**values)}) após "
                    f"{after} s; {counts.get('stopped', 0)} não tentados, "
                    f"{stored} das cópias guardadas, {counts.get('failed', 0)} falhas"
                )
            else:
                lines.append(
                    f"⚠ {source}: portal given up ({english.format(**values)}) after "
                    f"{after} s; {counts.get('stopped', 0)} not tried, {stored} from "
                    f"stored copies, {counts.get('failed', 0)} failed"
                )
        except Exception as exc:  # a report problem never changes the run
            logger.warning("Portal stop entry of {} not shown: {}", source, exc)
    return lines


def _curation_notice_line(output_dir: str) -> Optional[str]:
    """Spec 046: the GitHub notice with the count per outcome of the curation
    report of this run, or None when there is no readable report."""
    path = os.path.join(output_dir, "curation_report.json")
    try:
        with open(path, encoding="utf-8") as handle:
            counts = json.load(handle)["counts"]
        return (
            "::notice::Curadoria: {applied} aplicadas, {already_matched} já iguais, "
            "{conflict} conflitos, {invalid} inválidas, {missing_record} sem registro, "
            "{superseded} substituídas.".format(**counts)
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _access_check_retry_lines(retries: dict, portuguese: bool = False) -> list:
    """One line per source whose access check pages got a second try in
    this weekly (spec 025)."""
    lines = []
    for source, entry in sorted(retries.items()):
        try:
            retried = entry.get("retried", 0)
            recovered = entry.get("recovered", 0)
            pause = f"{(entry.get('pause_s') or 0) / 60:g} min"
            if portuguese:
                lines.append(
                    f"🔁 {source}: {retried} páginas de captcha pedidas de novo "
                    f"após {pause}; {recovered} recuperadas, "
                    f"{retried - recovered} ainda faltando"
                )
            else:
                lines.append(
                    f"↻ {source}: {retried} access check pages asked again after "
                    f"{pause}; {recovered} recovered, {retried - recovered} "
                    "still missing"
                )
        except Exception as exc:  # a report problem never changes the run
            logger.warning("Access check retry entry of {} not shown: {}", source, exc)
    return lines


def _notify(
    results,
    crit_failed,
    finalize: Optional[dict] = None,
    stops: Optional[dict] = None,
    retries: Optional[dict] = None,
):
    from src.notifications.telegram import send_telegram_message

    head = "❌ Weekly ETL FALHOU" if crit_failed else "✅ Weekly ETL concluído"
    lines = [head, ""]
    for r in results:
        mark = "✓" if r["ok"] else "✗"
        lines.append(f"{mark} {r['name']} — {_describe_rc(r['rc'])}")
    if crit_failed:
        lines.append("")
        lines.append(
            "Fases críticas que falharam: " + ", ".join(r["name"] for r in crit_failed)
        )
    if finalize and not finalize.get("finalized") and not finalize.get("skipped"):
        lines.append("")
        lines.append(f"⚠️ SQLite finalize falhou: {finalize.get('reason')}")
    stop_lines = _portal_stop_lines(stops or {}, portuguese=True)
    stop_lines += _access_check_retry_lines(retries or {}, portuguese=True)
    if stop_lines:
        lines.append("")
        lines.extend(stop_lines)
    send_telegram_message("\n".join(lines))


def _reset_if_rule_version_changed() -> None:
    """FR-024 (spec 020): rebuild once when the database was built under other
    key/hash/id rules. Since spec 021 ``make weekly-flows`` keeps the database
    (``make db-ensure`` only creates a missing one), so this is the guard of
    the persistent database: bumping ``HORIZON_RULE_VERSION`` makes the next
    weekly start from scratch, keeping the id history."""
    from src.adapters.database.horizon_id_store import sqlite_path_from_url
    from src.flows.maintenance.horizon_ids import (
        reset_database,
        rule_version_requires_reset,
    )

    database_url = os.getenv("DATABASE_URL", "sqlite:///db/horizon.db")
    try:
        needs_reset = rule_version_requires_reset(sqlite_path_from_url(database_url))
    except ValueError:  # not a SQLite file: nothing to compare
        return
    if needs_reset:
        logger.warning(
            "Database rule version differs from the code's; rebuilding it once "
            "before the phases (FR-024)."
        )
        reset_database(database_url)


def _run_pending_migrations() -> None:
    """Spec 021: the database persists between runs, so tables added by a new
    version of the ETL must reach an existing file before the phases use them
    (until now the migrations ran lazily inside two phases)."""
    from src.adapters.database.horizon_id_store import sqlite_path_from_url
    from src.flows.maintenance.horizon_ids import _run_migrations

    database_url = os.getenv("DATABASE_URL", "sqlite:///db/horizon.db")
    try:
        exists = os.path.exists(sqlite_path_from_url(database_url))
    except ValueError:  # not a SQLite file
        exists = True
    if exists:
        _run_migrations(database_url)


def run_weekly(
    campus_name: Optional[str] = None,
    output_dir: str = "data/exports",
) -> int:
    """Run every weekly phase in its own subprocess. Returns a process exit code."""
    campus = (campus_name or "").strip()
    # Spec 021 (R8): the phases tell this weekly's listings from older ones by
    # this start time (inherited by every phase subprocess).
    os.environ["HORIZON_WEEKLY_STARTED_AT"] = datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    _run_pending_migrations()
    _reset_if_rule_version_changed()
    # Spec 024: the portals given up are reported per weekly.
    clear_portal_stops()
    results = []
    for name, argv_tail, timeout, _crit, mode in _PHASES:
        if name == "zip_exports":
            blockers = _archive_blockers(results)
            if blockers:
                # Recorded as a non-critical failure, not run (spec 029).
                logger.error(
                    "phase 'zip_exports' skipped: {} failed", ", ".join(blockers)
                )
                results.append(
                    {"name": name, "ok": False, "rc": SKIPPED, "critical": False}
                )
                continue
        if name == "parquet_archive" and not any(
            r["name"] == "zip_exports" and r["ok"] for r in results
        ):
            # Spec 038: no new JSON archive, so no new Parquet archive; both stay
            # as they were.
            logger.error(
                "phase 'parquet_archive' skipped: zip_exports did not build the archive"
            )
            results.append(
                {"name": name, "ok": False, "rc": SKIPPED, "critical": False}
            )
            continue
        results.append(_run_phase(name, argv_tail, timeout, campus, output_dir, mode))

    # Every phase subprocess has exited, so no connection holds the file: move
    # the write-ahead log into db/horizon.db so the file (and the CI artifact
    # built from it) is complete on its own. Never changes the exit code.
    finalize = finalize_sqlite_database(os.getenv("DATABASE_URL"))
    logger.info("SQLite finalize: {}", finalize)

    failed = [r for r in results if not r["ok"]]
    crit_failed = [r for r in failed if r["critical"]]

    logger.info("=== Weekly pipeline summary ===")
    for r in results:
        logger.info(
            "  {} {} ({})", "✓" if r["ok"] else "✗", r["name"], _describe_rc(r["rc"])
        )
    stops = read_portal_stops()
    for line in _portal_stop_lines(stops):
        logger.warning("  {}", line)
    retries = read_access_check_retries()
    for line in _access_check_retry_lines(retries):
        logger.info("  {}", line)
    curation_line = _curation_notice_line(output_dir)
    if curation_line:
        print(curation_line, flush=True)
    _write_phase_summary(results, PHASE_SUMMARY_PATH)

    try:
        _notify(results, crit_failed, finalize=finalize, stops=stops, retries=retries)
    except Exception as exc:  # notification must never change the run outcome
        logger.warning("Telegram summary failed: {}", exc)

    if crit_failed:
        logger.error(
            "Weekly pipeline FAILED — critical phases: {}",
            ", ".join(r["name"] for r in crit_failed),
        )
        return 1
    if failed:
        logger.warning(
            "Weekly pipeline completed with non-critical failures: {}",
            ", ".join(r["name"] for r in failed),
        )
    return 0


if __name__ == "__main__":
    _campus = sys.argv[1] if len(sys.argv) > 1 else None
    _out = sys.argv[2] if len(sys.argv) > 2 else "data/exports"
    sys.exit(run_weekly(campus_name=_campus, output_dir=_out))
