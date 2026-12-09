# Implementation Plan: research_hub curation as a source of truth

**Branch**: `046-research-hub-curation` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/046-research-hub-curation/spec.md`

## Summary

A versioned curation file (`data/curation/horizon_curations.json`), written by
research_hub and merged by Pull Request, becomes a source of every weekly run
with priority over Lattes, SigPesq and CNPq. Two operations, both keyed by
`horizon_id`:

- `set_field` (researcher, group and initiative campus; person name;
  initiative status; organization name) is applied **at export time** by one
  step over the exported files (`apply_curation_overlay_task`, research R5): the database keeps the source value, so the run can tell
  `applied`, `already_matched` and `conflict`, writes nothing, and a rebuild
  equals an incremental run (research R1).
- `merge` (person, organization, research group) is applied **in the
  database** by a new non-critical phase `apply_curation`, between
  `linkedin_links` and `assign_horizon_ids`, with the existing merge machinery
  (`PersonConsolidator.consolidate_pair`, a new group and organization merge)
  and `horizon_merge_log`, now with a pinned kept id, so the next phase
  publishes the merged ids as aliases with reason `merge` (R2, R3).

Each run publishes `curation_report.json` inside `exports_canonical.zip`
with one outcome per operation.

## Technical Context

**Language/Version**: Python 3.12 (CI 3.12.16)

**Primary Dependencies**: Prefect 3 (flows), SQLAlchemy and sqlite3, loguru;
existing modules `horizon_id_assigner`, `person_consolidator`,
`reference_consolidator`, the export flow (`canonical_data`),
`pii_anonymizer` (CPF and phone patterns). No new dependency.

**Storage**: SQLite `db/horizon.db` (persistent between runs); one new nullable
column `horizon_merge_log.pinned_horizon_id` (migration).

**Testing**: pytest (unit tests for the parser, overlay, merges and pinned ids;
flow tests for the phase; export tests on a small database).

**Target Platform**: GitHub Actions weekly (`weekly-etl.yml`) and local
`make weekly-flows`.

**Project Type**: ETL pipeline (CLI phases orchestrated by
`weekly_orchestrator`).

**Performance Goals**: the curation adds less than one minute to the weekly
for a file of hundreds of operations (one in-memory id derivation in
`apply_curation`, one overlay lookup per exported record).

**Constraints**: never fails the run because of the file (FR-003, R9); no
CPF or phone number in any output (FR-014); no third-party library or Docker
change; nothing to the org repository before the manager's validation.

**Scale/Scope**: about 78,000 `horizon_id`s; the file is expected to hold
hundreds of operations.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|---|---|---|
| I. Ports & Adapters | The parser, validation, ordering and outcome rules are pure functions in `src/core/logic/curation_rules.py`; file reading, database merges and export overlay sit in adapters and the flow | Pass |
| II. Domain-First | No change to `research_domain` entities; merges reuse the domain tables as they are | Pass |
| III. Prefect orchestration | New phase `apply_curation` is a Prefect flow (`src/flows/maintenance/apply_curation.py`), started from `app.py` and listed in `_PHASES` | Pass |
| IV. Audit-driven quality | Every operation has an outcome in `curation_report.json`; the log has the counts | Pass |
| V. LGPD | Operations with a CPF or phone pattern are rejected and never copied; the file is public by design and holds curator logins only | Pass |
| Data integrity, rule 1–2 (incremental, idempotent) | `set_field` writes nothing; a merge already done resolves to `already_matched` and writes nothing | Pass |
| Rule 3 (re-creatable, rule version) | A rebuild re-applies the same file and gives the same result; id rules for uncurated data unchanged, so `HORIZON_RULE_VERSION` stays 10 (R3) | Pass |
| Rule 4 (published identity history) | Merged ids stay resolvable as aliases (`merge`); the history is still only used for ids | Pass |
| Rule 7 (sources of truth) | The curation file is a source input of this repository, like `data/lattes_run/lattes.list`; no ETL artifact feeds the run | Pass |
| Development workflow | Spec kit; tests first per contract; two local runs then the fork | Pass |

Re-check after Phase 1: unchanged, all pass. No complexity to justify.

## Project Structure

### Documentation (this feature)

```text
specs/046-research-hub-curation/
├── plan.md              # This file
├── research.md          # Phase 0 (R1–R9)
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/
│   └── curation-file.md # Phase 1: file, effects, report
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
data/curation/horizon_curations.json      # new, versioned (empty list at first)
.gitignore                                # !data/curation/ exceptions

src/core/logic/curation_rules.py          # new, pure: parse, validate, order,
                                          #   supersede, outcome of set_field
src/core/logic/curation_overlay.py        # new: CurationOverlay (campus, name,
                                          #   status lookups for the exporter)
src/core/logic/curation_merge.py          # new: merge of research groups and
                                          #   organizations; person via
                                          #   PersonConsolidator.consolidate_pair
src/core/logic/horizon_id_assigner.py     # _apply_merges honours pinned ids
src/adapters/database/horizon_id_store.py # record_merge(pinned_horizon_id=...),
                                          #   load the column with the merges
src/db/migrations.py                      # new migration: pinned_horizon_id
src/flows/exports/curation_overlay.py     # new: applies the overlay to the
                                          #   exported files
src/flows/exports/canonical_data.py       # apply_curation_overlay_task before
                                          #   the advisorship mart and graphs;
                                          #   writes curation_report.json
src/flows/maintenance/apply_curation.py   # new Prefect flow (phase)
src/flows/pipelines/weekly_orchestrator.py# phase between linkedin_links and
                                          #   assign_horizon_ids; ::notice:: counts
app.py                                    # "apply_curation" entry
docs/operations/automation.md             # how the curation file works
docs/backlog.md                           # follow-ups (undo merge, more fields)

tests/test_curation_rules.py              # contract section 1 (parser, outcomes)
tests/test_curation_overlay.py            # overlay rules on payloads
tests/test_curation_export.py             # contract section 2 (export files)
tests/test_curation_merge.py              # merges, aliases, idempotency
tests/test_horizon_id_assigner.py         # pinned merge keeps the chosen id
tests/test_apply_curation_flow.py         # phase, report, failure isolation
tests/test_weekly_orchestrator.py         # phase order
```

**Structure Decision**: single project, same layout as spec 037
(`linkedin_links`): pure rules in `src/core/logic`, a maintenance flow in
`src/flows/maintenance`, the phase in `weekly_orchestrator._PHASES`.

## Implementation notes

1. **Inventory first**: the JSON paths of every exported person name,
   organization name, initiative status and record campus (tasks.md T010);
   the overlay covers each path, and a test checks every occurrence in a set
   of export files.
2. **Order inside `apply_curation`**: parse → derive ids in memory
   (`derive` + `reconcile`) → resolve every merge → apply merges in
   `created_at` order, one transaction each → write
   `data/reports/curation_merge_outcomes.json`.
3. **Merge chains**: after each merge, the resolver map is updated (the
   merged ids point to the kept id), so a later merge of the kept record
   follows it.
4. **Export**: `apply_curation_overlay_task` builds `CurationOverlay` from the
   file and the ids stored by `assign_horizon_ids`, rewrites the changed
   export files and writes the `set_field` outcomes; the report step joins
   them with the merge outcomes in `data/exports/curation_report.json` before
   `zip_exports`.
5. **Empty start**: the repository ships `{"format_version": 1,
   "operations": []}`, so the first run reports `read` with 0 operations.

## Complexity Tracking

No violation to justify.
