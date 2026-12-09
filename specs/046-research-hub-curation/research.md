# Research: research_hub curation as a source of truth

**Feature**: `046-research-hub-curation` | **Date**: 2026-12-09

Every decision below was checked against the code of `main` at commit
`261e437` (org main with specs 042–044) and the org export of 2026-12-05.

## R1. Where field corrections are applied: at export time, never in the database

**Decision**: A `set_field` changes nothing in the database. One step of the
export flow reads the valid corrections and overlays them on the exported
records, after the sources have been merged (where: R5).

**Rationale**:
- The database keeps the source value, so every run can compare it with
  `old_value` / `new_value` and report `already_matched` or `conflict`
  (FR-009) without keeping a second copy.
- Nothing is written, so a second run with the same file writes nothing
  (FR-012) and a rebuild gives the same export as an incremental run: the
  overlay depends only on the file and the source data.
- The graphs and marts are built from the exported JSON files
  (`people_relationship_graph_generator` reads `researchers_canonical.json`,
  `initiatives_canonical.json`, …), so the correction reaches them too.
- The researcher's campus is not stored anywhere: `ExportCampusResolver`
  infers it at export time from team and group links. An export-time overlay
  is the only place where it can be corrected.

**Alternatives rejected**:
- Writing the corrected value into the database in a phase of its own: the
  next ingestion of the same document would overwrite it, the phase would
  write again every run (breaking FR-012), and the researcher's campus has no
  column to write into.
- A new top-priority source in the field merge of spec 030
  (`attribute_assertions`): it covers only fields with assertions; campus and
  status do not have them.

## R2. Where merges are applied: a new weekly phase, `apply_curation`, in the database

**Decision**: A new phase `apply_curation` runs after `linkedin_links` and
before `assign_horizon_ids`. It merges the records in the database with the
existing machinery and records the merge in `horizon_merge_log`, so the
following `assign_horizon_ids` publishes the aliases.

**Rationale**:
- A merge has to move every link (team members, advisorships, group
  members, authorships, education, emails, proficiencies…).
  `PersonConsolidator.consolidate_pair(winner_id, loser_id)` already does this
  for persons, inside one transaction, and calls `record_merge` before
  deleting the loser. Doing the same at export time would mean rewriting every
  nested list of every table.
- `horizon_merge_log` already feeds `HorizonIdAssigner` (`_apply_merges`,
  `reconcile`), which publishes the loser ids as aliases with reason
  `merge`.
- Incremental run: after the merge the loser is gone; its source document is
  unchanged and skipped, so the loser is not created again. The operation
  then resolves to an id that is already an alias of the kept record, and the
  outcome is `already_matched`; nothing is written (FR-012).
- Rebuild: the loser is created again from its source and merged again in the
  same phase, so the result is the same as the incremental run.
- A changed source document that recreates the loser is merged again in that
  run.

**Alternatives rejected**:
- Merging at export time: see above; also the merge log and aliases live in
  the database.
- Running the merge before `consolidate_duplicates`: the automatic
  consolidation could then merge the kept record into another one and change
  the kept id.

## R3. The kept id of a curation merge is fixed

**Decision**: A curation merge records a `horizon_merge_log` row with a new
column `pinned_horizon_id` = `keep_horizon_id`. `_apply_merges` gives that id
to the surviving record, whatever the priority of the loser ids.

**Rationale**: Today `_apply_merges` keeps the highest-priority id among the
winner and the losers (a Lattes id beats a name hash). The spec says the kept
record is the one the curator chose (FR-007, FR-008). Without the pin, merging
a Lattes person into a name-only person would publish the Lattes id and make
the chosen id an alias.

**Rule version**: no change. The id rules for data without curation are the
same; a pinned merge only happens when a curation asks for it, and the
curation file is a source input. `HORIZON_RULE_VERSION` stays at 10 and no
rebuild is forced.

## R4. How an operation finds its record: the ids this run will assign

**Decision**: `apply_curation` runs `HorizonIdAssigner.derive()` and
`reconcile(history)` in memory (no write) to get, for the current database,
the map `horizon_id → (entity_type, row id)` and the alias map. The export
overlay reads the ids that `assign_horizon_ids` just stored
(`horizon_ids` and `horizon_id_aliases` tables).

**Rationale**:
- The row ids change on every rebuild; the `horizon_id` is the only stable
  key (spec FR-010). `derive` and `reconcile` are pure over the store and the
  history, so the ids found are the ones the next phase will write.
- An alias whose target exists resolves to the current id; an alias with no
  target (`retired`) or an unknown id gives `missing_record`.

**Cost**: one extra in-memory derivation (the assignment phase takes a few
minutes for about 78,000 ids; the derivation is part of that).

## R5. Where the six fields are changed: one step over the exported files

**Decision** (revised during implementation, T010–T013): the corrections are
applied by one step of the export flow, `apply_curation_overlay_task`
(src/flows/exports/canonical_data.py), after every `*_canonical.json` is
written and before the advisorship mart and the graphs read them. The step
reads the exported files, changes them in memory with `CurationOverlay`
(src/core/logic/curation_overlay.py) and rewrites only the files it changed,
in the format of `JsonSink`.

**Rationale**:
- The exporter writes these fields in many methods (ORM rows, SQL rows,
  nested lists) and `ResearchGroupExporter` writes the groups; hooking every
  writer would spread the rule over many places. The exported files carry
  every place in a few shapes, found by scanning the export of 2026-12-05
  (tasks.md T010).
- The researcher's campus is inferred by `ExportCampusResolver`; correcting
  the exported value covers it without touching the inference.
- The step depends only on the files, the curation file and the stored ids,
  so it is tested without a database, and a run with an empty file rewrites
  nothing.

**Paths changed** (tasks.md T010):

| Field | Paths |
|---|---|
| person name | root `name` of the five person files; every `person_id`/`person_name` and `supervisor_id`/`supervisor_name` pair; `research_groups[].members[]`, `.leaders[]` |
| person campus | root `campus` of the five person files |
| research group campus | root of `research_groups`; `initiatives[].research_group`; `research_groups[]` of the person files |
| initiative campus and status | root of `initiatives` and `advisorships`; `initiatives[]` of the person files |
| organization name | root of `organizations`; `organization` of initiatives and groups; `professional_activities[].institution_name` when `organization_id` is set |

**Not covered**: `academic_education[].institution` and
`professional_activities[].institution` are free text without an id; the
names inside `entity_change_logs` (history) and the marts built from the
database are left as they are.

**Source value**: read from the root record of the entity's own file
(`researchers`, `initiatives`, `research_groups`, `organizations`) before it is
changed; a campus is compared as its `horizon_id`. A status must be one the
run's initiatives already use.

**Alternatives rejected**:
- Hooks in every writer of `CanonicalDataExporter` and in
  `ExportCampusResolver` (first plan): many places, and the groups file is
  written by another exporter.
- A wrapping export sink: every task builds its own `JsonSink`, so the overlay
  would have to be threaded through all of them.

## R6. A name correction never changes the id (FR-005a)

**Decision**: the database is not changed (R1), so `assign_horizon_ids`
derives the id from the source name as before; the export shows the corrected
name under that id. Name-derived ids (`person:h:…`, rule `name`) stay stable.

## R7. File, validation and privacy

**Decision**:
- Path `data/curation/horizon_curations.json`, versioned: `.gitignore` gets
  `!data/curation/` and `!data/curation/horizon_curations.json`, like
  `data/lattes_run/lattes.list`.
- Pure parser `parse_curations(text) -> (operations, problems)`:
  `format_version` must be 1; each operation is checked for required fields,
  known `op`, known `entity_type`, accepted field (FR-005, FR-006a), unique
  `op_id` (both duplicates invalid), and privacy.
- Privacy: the CPF and phone patterns of `pii_anonymizer` (`_CPF_RE`,
  `_PHONE_RE`) are applied to every string value of the operation, including
  `reason`; a match makes the operation `invalid` with reason `personal data`
  and the value is never copied into the report or the log.
- Order: `created_at`, then `op_id` (FR-011). Two `set_field` on the same
  field of the same record: the latest wins, the other is `superseded`.

## R8. The report

**Decision**: `curation_report.json` in `data/exports/`, so `zip_exports`
puts it inside `exports_canonical.zip`. It merges two partial reports:
`apply_curation` writes the merge outcomes to
`data/reports/curation_merge_outcomes.json`; `export_canonical` adds the
`set_field` outcomes and writes the final report. The weekly log prints one
`::notice::` line with the count per outcome. Slack is unchanged (spec 040
messages never carry data totals).

## R9. Failure isolation

**Decision**: `apply_curation` is non-critical (like `linkedin_links`): an
exception is logged, the phase fails and the run goes on without merges. The
overlay in the exporter catches its own errors and exports without
corrections. A missing or malformed file is never an error (FR-003). Each
merge runs in its own transaction; one that fails is reported as `invalid`
with the error class, and the others go on.
