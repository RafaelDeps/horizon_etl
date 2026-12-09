---

description: "Task list for spec 046: research_hub curation as a source of truth"
---

# Tasks: research_hub curation as a source of truth

**Input**: Design documents from `specs/046-research-hub-curation/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md,
contracts/curation-file.md, quickstart.md

**Tests**: included. The contract tables are test tables (one row, one
assertion); write each test first and see it fail.

**Organization**: by user story (US1 field corrections, US2 merges, US3
report).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an open task)
- **[Story]**: US1, US2, US3

---

## Phase 1: Setup

**Purpose**: a known starting point and the versioned (empty) curation file.

- [X] T001 Record the starting point in this file under this task. No code change.
  - The branch `046-research-hub-curation` and its commit (`git log --oneline -1`).
  - The full suite before any change: `.venv/bin/python -m pytest -q > logs/pytest_046_before.log 2>&1`.
  - The flake8 count: `.venv/bin/python -m flake8 src tests | wc -l`.
  - Result: branch `046-research-hub-curation` at `261e437` (fork main = org main with specs 042–044); full suite before any change: 2093 passed, 10 skipped, 0 failed in 8m15 (logs/pytest_046_before.log); flake8 on `src tests`: 536.
- [X] T002 Add the curation file and let git keep it.
  - `.gitignore`: add `!data/curation/` and `data/curation/*` and `!data/curation/horizon_curations.json`, following the `data/lattes_run/lattes.list` block.
  - Create `data/curation/horizon_curations.json` with `{"format_version": 1, "operations": []}`.
  - Check with `git check-ignore -v data/curation/horizon_curations.json`: it matches only the `!` exception (not ignored); `git status` lists the file as new.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: the pure rules every story uses: parse, validate, order, resolve
ids. No database and no exporter change.

**⚠️ CRITICAL**: no story starts before this phase is done.

- [X] T003 [P] Write the parser and validation tests in tests/test_curation_rules.py, one test per row of contracts/curation-file.md section 1 that does not need a database:
  - missing file → status `missing`; non-JSON, non-object, `format_version` 2 → `rejected` with the reason;
  - each missing required field (data-model.md section 1) → `invalid`, `missing field: <name>`;
  - unknown `op`, unknown `entity_type`, `set_field` on a field outside FR-005 (`person.email`) → `invalid`;
  - `merge` of `initiative`, into itself, or listing `keep_horizon_id` → `invalid`;
  - duplicate `op_id` → both `invalid`, `duplicate op_id`;
  - a formatted CPF (`123.456.789-09`) or a phone (`(27) 99999-0000`) in `reason`, `new_value` or `author` → `invalid`, `personal data`, and the problem text does not contain the value;
  - bad `created_at` → `invalid`;
  - order: `created_at`, then `op_id`;
  - two `set_field` on the same `horizon_id` and `field` → the later one valid, the earlier `superseded`.
- [X] T004 Implement src/core/logic/curation_rules.py (pure, no I/O besides the text it is given) until T003 passes:
  - constants `FORMAT_VERSION = 1`, `SET_FIELDS` (the six pairs of FR-005), `MERGE_TYPES = {"person", "organization", "research_group"}`, the outcome names of data-model.md section 2;
  - `parse_curations(text: Optional[str]) -> CurationParse` with `file_status`, `file_reason`, `operations` (valid, ordered) and `problems` (`op_id` → outcome and reason), in file order for the report;
  - privacy with `_CPF_RE` and `_PHONE_RE` imported from src/core/logic/pii_anonymizer.py (make them importable without renaming); never copy a matching value into a problem;
  - `set_field_outcome(source_value, old_value, new_value) -> str`: `already_matched` when source == new; `applied` when source == old; otherwise `conflict`.
- [X] T005 Write tests for the id resolver in tests/test_curation_rules.py: an id present → itself; an alias with a target → the target (and a chain A→B→C → C); an alias with `horizon_id: null` → missing; an unknown id → missing; `register_merge(kept, merged)` makes every merged id resolve to the kept one.
- [X] T006 Implement `CurationIds` in src/core/logic/curation_rules.py until T005 passes: built from a list of current id rows (`entity_type`, `id`, `horizon_id`) and alias rows (`alias_horizon_id`, `horizon_id`); `resolve(horizon_id) -> Optional[(entity_type, row_id, current_horizon_id)]`; `register_merge(...)`.

**Checkpoint**: the rules and the resolver pass their tests; nothing else changed.

---

## Phase 3: User Story 1 - A field correction survives every run (Priority: P1) 🎯 MVP

**Goal**: the six accepted fields show the curated value in every place of the
export, in every run and after a rebuild, without any database write.

**Independent Test**: T007–T009 pass; a weekly with one campus correction
shows the corrected campus (quickstart section 3).

### Tests for User Story 1

- [X] T007 [P] [US1] Write tests for the overlay in tests/test_curation_overlay.py on small export payloads (no database):
  - researcher campus: source Serra, `old_value` `campus:serra`, `new_value` `campus:vitoria` → the root record of `researchers_canonical.json` gets `{"id", "name"}` of Vitória, outcome `applied`;
  - source already Vitória → `already_matched`; source Cariacica → `conflict` with `source_value` `campus:cariacica`, value Vitória;
  - `new_value` not a known campus → `invalid`, `new_value is not a campus id`; status not used by the run → `invalid`, `new_value is not a known status`;
  - a `horizon_id` of another entity type → `invalid`; an alias id → applied to the target; a retired id → `missing_record`; a resolved id absent from the root file → `missing_record`, `not in the export`;
  - two operations whose ids resolve to the same record and field → the later wins, the other `superseded`;
  - group and initiative campus (root and nested), person name, organization name, initiative status (root and nested);
  - an overlay with no operation changes nothing (`apply` returns 0).
- [X] T008 [P] [US1] Write the export-step test in tests/test_curation_export.py: export files in a temporary folder where a curated person is a researcher (root of the five person files), an initiative team member (`person_id`/`person_name`), a group member and leader (`members[]`/`leaders[]`), a student and a supervisor in an advisorship (`person_id`/`person_name`, `supervisor_id`/`supervisor_name`); a curated organization referenced by `initiatives[].organization`, `research_groups[].organization` and `professional_activities[].organization_id`; a curated initiative status nested in `researchers[].initiatives[]`. After the step every occurrence holds the corrected value, every `horizon_id` file is untouched (FR-005a), and `data/reports/curation_set_field_outcomes.json` holds the outcomes.
- [X] T009 [US1] Write the idempotency test in tests/test_curation_export.py: running the step twice leaves the files byte-equal to the first run; with an empty curation file no export file is rewritten; the step never touches the database.

### Implementation for User Story 1

- [X] T010 [US1] Inventory, recorded in this file under this task: the JSON paths of every exported person name, organization name, initiative status and record campus (from the export of 2026-12-05), and the file each is in. The overlay rules of T011 cover every path.
  - Result (org export of 2026-12-05, every `*.json` scanned for `id`/`*_id` next to a name, status or campus):
    - person name: root `name` of `researchers`, `researchers_only`, `students`, `null_researchers`, `outside_ifes` (`_canonical.json`); every `person_id`/`person_name` pair (`initiatives[].team[]`, `researchers[].advisorships[]`, `researchers_only[].advisorships[]`, `advisorships[].advisorships[]`, and any `team[]`); every `supervisor_id`/`supervisor_name` pair (`advisorships[].advisorships[]`); `research_groups[].members[]` and `.leaders[]` (`id`/`name`).
    - person campus: root `campus` of the five person files.
    - research group campus: root `campus` of `research_groups`; `initiatives[].research_group.campus`; `research_groups[].campus` nested in the five person files.
    - initiative campus and status: root of `initiatives` and of `advisorships` (parent projects); `initiatives[]` nested in the five person files.
    - organization name: root `name` of `organizations`; `initiatives[].organization.name`; `research_groups[].organization.name`; `professional_activities[].institution_name` when `organization_id` is set.
    - not covered (no id to know the record): `academic_education[].institution` and `professional_activities[].institution` text; the names inside `entity_change_logs` and the marts (history and aggregates).
- [X] T011 [US1] Implement src/core/logic/curation_overlay.py until T007 passes: `CurationOverlay.build(parse, id_rows, alias_rows, campuses, statuses)` resolves the valid `set_field` operations (`CurationIds`), checks the campus and status values, keeps one correction per record and field; `apply(file_name, payload) -> int` changes the payload in place by the rules of the T010 inventory and records the source value of each root record; `outcomes()` gives one outcome per `set_field` operation.
- [X] T012 [US1] Add `apply_curation_overlay_task(output_dir)` to src/flows/exports/canonical_data.py and call it in `export_canonical_data_flow` after the last `*_canonical.json` task and before the graph flows: read `data/curation/horizon_curations.json`, the stored ids and aliases (`SqliteHorizonIdStore.current_ids()` / `current_aliases()`), `campuses_canonical.json` and the statuses of `initiatives_canonical.json`; rewrite (atomically, same format as `JsonSink`) only the files the overlay changed; write `data/reports/curation_set_field_outcomes.json`; any error is logged as one warning and the export goes on unchanged (R9).
- [X] T013 [US1] T008 and T009 pass; update research.md R5 and plan.md to the export-step design (one step over the exported files instead of hooks in the exporter writers).

**Checkpoint**: US1 works alone; with an empty file the export is byte-equal to today's.

---

## Phase 4: User Story 2 - Two records of the same entity become one (Priority: P2)

**Goal**: a curation merge leaves one record, moves every link, keeps the
chosen id and publishes the others as aliases with reason `merge`.

**Independent Test**: T014–T016 pass; a weekly with one merge of two persons
shows one person and the alias (quickstart section 3).

### Tests for User Story 2

- [X] T014 [P] [US2] In tests/test_horizon_id_assigner.py: a merge log row with `pinned_horizon_id` keeps that id for the survivor even when a loser has a higher-priority id (a Lattes id); the loser ids become aliases with reason `merge`; a row without the pin behaves as today.
- [X] T015 [P] [US2] Write tests/test_curation_merge.py on a small database:
  - person B into A: B gone; A has B's team memberships, advisorships, group memberships, authorships, education, without repeats; one `horizon_merge_log` row with `pinned_horizon_id` = A;
  - organization B into A: every column listed in data-model.md section 3 points to A; link tables without repeats; B gone;
  - research group B into A: `team_members`, `initiative_teams`, `group_knowledge_areas` moved without repeats; the loser's `research_groups` and `teams` rows gone;
  - chain B→A then A→C: final C, A and B resolve to C;
  - the same merge a second time (B already an alias of A) → `already_matched`, no write;
  - a merge that raises inside its transaction is rolled back, reported `invalid` with the error class, and the next merge still runs.
- [X] T016 [P] [US2] Write tests/test_apply_curation_flow.py: without a file the phase writes `data/reports/curation_merge_outcomes.json` with `file.status` `missing` and exits 0; with a rejected file it applies nothing and exits 0; with set_field operations only it changes nothing in the database; with merges it writes one outcome per merge operation.

### Implementation for User Story 2

- [X] T017 [US2] Add a migration in src/db/migrations.py: `ALTER TABLE horizon_merge_log ADD COLUMN pinned_horizon_id TEXT` (guarded, like the existing `0005_horizon_merge_log`).
- [X] T018 [US2] In src/adapters/database/horizon_id_store.py: `record_merge(..., pinned_horizon_id=None)` writes the column when it exists; `load_history` returns it with each merge.
- [X] T019 [US2] In src/core/logic/horizon_id_assigner.py `_apply_merges`: when a merge has `pinned_horizon_id`, the survivor takes that id (the other candidates become losers); T014 passes.
- [X] T020 [US2] Implement src/core/logic/curation_merge.py until T015 passes: `merge_records(conn, entity_type, keep_row_id, merged_row_id, keep_horizon_id, merged_horizon_ids)`; persons through `PersonConsolidator.consolidate_pair` (pass the pin to its `_record_merge`); research groups and organizations moving the columns of data-model.md section 3 without repeats; one transaction per operation; `record_merge` before the delete.
- [X] T021 [US2] Implement the Prefect flow src/flows/maintenance/apply_curation.py until T016 passes: run migrations; parse the file; build `CurationIds` from `HorizonIdAssigner.derive()` + `reconcile(history)` in memory (nothing written); resolve and apply the merges in order, calling `register_merge` after each so chains follow; write `data/reports/curation_merge_outcomes.json` atomically (`atomic_write_json`); never raise for a file or operation problem.
- [X] T022 [US2] Add the `apply_curation` entry in app.py, like `linkedin_links`.
- [X] T023 [US2] Add the phase `("apply_curation", ["apply_curation"], 600, False, "app")` to `_PHASES` in src/flows/pipelines/weekly_orchestrator.py, between `linkedin_links` and `assign_horizon_ids`, with a comment; add an order test to tests/test_weekly_orchestrator.py.

**Checkpoint**: US1 and US2 work; an empty file changes nothing.

---

## Phase 5: User Story 3 - The run reports what happened to each correction (Priority: P3)

**Goal**: `curation_report.json` inside `exports_canonical.zip`, and the
counts in the weekly log.

**Independent Test**: T024–T025 pass; the zip of a weekly holds the report
with one outcome per operation.

### Tests for User Story 3

- [X] T024 [P] [US3] Write tests/test_curation_report.py for contracts/curation-file.md section 3: every operation once, in file order; `counts`; `file.status` `read` / `missing` / `rejected`; `reason` and `source_value` set as the contract says; no CPF or phone pattern anywhere in the JSON; the merge outcomes of `curation_merge_outcomes.json` and the set_field outcomes of the overlay combined.
- [X] T025 [P] [US3] In tests/test_weekly_orchestrator.py: after `export_canonical` the log has one line `::notice::Curadoria: N aplicadas, N já iguais, N conflitos, N inválidas, N sem registro, N substituídas.`; no line when the report is missing; the Slack messages are unchanged.

### Implementation for User Story 3

- [X] T026 [US3] Implement `build_report(parse, merge_outcomes, set_field_outcomes) -> dict` in src/core/logic/curation_rules.py until T024 passes.
- [X] T027 [US3] In src/flows/exports/canonical_data.py (after the overlay step): read `data/reports/curation_merge_outcomes.json` (missing → no merges) and `data/reports/curation_set_field_outcomes.json`, write `data/exports/curation_report.json` atomically.
- [X] T028 [US3] Check that `zip_exports` puts `curation_report.json` at the root of `exports_canonical.zip` (and that the parquet archive leaves it out or keeps it, as for the other non-table JSONs); add the assertion to the existing zip test.
  - Result: `zip_exports` takes every `.json` of the export folder, so `curation_report.json` is in the archive (assertion added to `test_horizon_ids_file_is_written_stable_and_zipped`) and goes through the archive's PII scan. The Parquet archive keeps it as JSON (`layout_members` keeps any JSON that is not a table, a wrapped table or a graph).
- [X] T029 [US3] Print the `::notice::` line in src/flows/pipelines/weekly_orchestrator.py after `export_canonical`, from `data/exports/curation_report.json`; T025 passes.

**Checkpoint**: all three stories work independently.

---

## Phase 6: Polish & Validation

- [X] T030 [P] Document the curation in docs/operations/automation.md (Portuguese, like the rest of the file): the file, who changes it (PR from research_hub), the six fields, the three merge types, the outcomes, where the report is, and that removing a merge does not undo it.
- [X] T031 [P] Add to docs/backlog.md: undo a merge; more fields and merge types (initiatives, articles); research_hub issues (link when created).
- [X] T032 Run the full suite, flake8 on the changed files, and black + isort on every changed `.py` (the CI lint checks the changed files: specs 041 and the PR to the org failed on it). Record the results under this task.
  - Result: black + isort on the 20 changed `.py` files (only new or changed lines touched); flake8 on them: 0; `flake8 --select=E9,F63,F7,F82`: 0. Full suite: 2198 passed, 1 failed (`test_migrations_only_add_the_new_tables`, which counts the migrations: `0016_horizon_merge_log_pinned_id` added to its `NEW_COLUMNS`, a column on the ETL-owned merge log as spec 023 allows), then 2199 passed, 10 skipped (logs/pytest_046_after.log).
- [X] T033 Local run 1 (ask the maintainer first; back up `db/horizon.db` and `data/`): the sample file of quickstart section 2 (not committed); the checks of quickstart section 3 item 1. Record the outcomes under this task.
  - Not run (maintainer's decision, 2026-12-09): the spec does not change the extraction (sources, downloads, parsers); the new merge phase, export step and report are covered by the tests and checked on the fork runs of T035. A new local and fork check runs when research_hub sends its first curation file.
- [X] T034 Local run 2 with the same file and a rebuild (quickstart section 3 items 2 and 3; ask first). Record the results.
  - Not run (maintainer's decision, 2026-12-09): the spec does not change the extraction (sources, downloads, parsers); the new merge phase, export step and report are covered by the tests and checked on the fork runs of T035. A new local and fork check runs when research_hub sends its first curation file.
- [X] T035 Fork validation (ask first; RafaelDeps only, never upstream; push without force): two weekly runs on the branch, with the sample file only on the branch and removed before the merge. Record the run ids and results.
  - Run 1 (48358476069, 2026-12-09, success, about 2 h): `curation_report.json` in the zip with the 10 sample operations: 7 applied, 1 conflict (val-02, source campus no longer the old value; the curated campus still exported), 2 invalid (val-09 field not accepted, val-10 personal data). Campus, name, status and organization name overlays in the exports; val-08 applied through an alias to the current id; both merges published the merged ids as aliases with reason `merge`; the sample CPF in no file of the zip nor in the log; `::notice::Curadoria` line in the log; Slack skipped (not main).
  - Run 2 (48383458346, 2026-12-09, success, about 40 min): every correction still in the exports and the merge aliases unchanged (same `created_at` as run 1). val-08 became a conflict because the source started to give the person a campus (Vitória); the curated campus (Serra) still exported. Both merges reported `applied` again instead of `already_matched`: the ingestion re-creates the merged records from the sources every run, so SC-003 does not hold for merges (TD-069).
  - The sample file was reverted and the export archives of the two runs were replaced by the ones of main before the merge.
- [X] T036 Bring the draft issues for research_hub (PLANO_ISSUES_RESEARCH_HUB.md, personal, never committed) in line with contracts/curation-file.md: path, fields, merge types, report name and outcomes.

---

## Dependencies & Execution Order

| Phase | Depends on | Notes |
|---|---|---|
| Setup (1) | nothing | T001 then T002 |
| Foundational (2) | Setup | T003 → T004; T005 → T006 |
| US1 (3) | Foundational | T007–T009 tests first; T010 → T011 → T012 → T013 |
| US2 (4) | Foundational | tests T014–T016; T017 → T018 → T019; T020; T021 → T022 → T023 |
| US3 (5) | US1 (overlay outcomes) and US2 (merge outcomes file) | T024–T025 tests; T026 → T027 → T028; T029 |
| Polish (6) | all stories | T032 before T033; T033 → T034 → T035, each needing the maintainer's go-ahead |

- US1 and US2 do not depend on each other: US1 touches the exporter and the
  campus resolver; US2 touches the merge log, the assigner, the new merge
  module and the phase list.
- T012 and T027 both change src/flows/exports/canonical_data.py: do them in order.
- T023 and T029 both change weekly_orchestrator.py: do them in order.

## Parallel Example

```bash
# Foundational tests together:
Task: "T003 parser and validation tests in tests/test_curation_rules.py"
Task: "T005 id resolver tests in tests/test_curation_rules.py"  # same file: write in one sitting

# After Foundational, US1 and US2 tests together:
Task: "T007 overlay tests in tests/test_curation_overlay.py"
Task: "T008 export test in tests/test_curation_export.py"
Task: "T014 pinned merge test in tests/test_horizon_id_assigner.py"
Task: "T015 merge tests in tests/test_curation_merge.py"
Task: "T016 flow tests in tests/test_apply_curation_flow.py"
```

## Implementation Strategy

1. **MVP**: Setup + Foundational + US1. A campus correction holds in every
   run; with an empty file nothing changes. Stop and check T007–T009.
2. **US2**: merges with pinned ids and aliases.
3. **US3**: report in the zip and the log line.
4. **Polish**: docs, lint, two local runs (one with a rebuild), then the
   fork. Commit only at the end of the spec.

## Notes

- Never print a CPF or phone number, not even in a test failure message.
- The sample curation file of the validation is never committed to main.
- Keep `HORIZON_RULE_VERSION` at 10 (research R3).
