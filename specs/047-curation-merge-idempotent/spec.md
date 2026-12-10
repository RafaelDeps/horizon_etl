# Feature Specification: Curated Merges Hold From Ingestion (TD-069)

**Feature Branch**: `047-curation-merge-idempotent`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "Stop redoing a curated merge on every run (TD-069): once a curation merge has joined two records, the next runs must keep them joined from the ingestion on, so the database does not change and the curation report says already_matched."

## Background

Spec 046 made `data/curation/horizon_curations.json` a source of truth for the
Horizon data. A `merge` operation (`entity_type`, `keep_horizon_id`,
`merged_horizon_ids`) is applied in the curation step, after ingestion. The
step moves every link to the kept record, removes the merged records and
publishes their ids as aliases of the kept one, with reason `merge`.

The ingestion does not know about these merges. On the next run the source
(Lattes, SigPesq or CNPq) still describes the merged record, so the ingestion
creates it again, and the curation step merges it again:

- Fork run 48383458346 created again the organization "Universidade Federal
  do Espí­rito Santo, UFES, Brasil" and the person "Pedro V. M. Dixini".
- Org weekly runs 48446844758 and 48464922955 (branch `weekly-curadoria-serra`)
  reported `applied` on both runs for the 4 person merges sent by research_hub,
  for example "Karin Satie Komatti" into Karin Satie Komati.

The exports are right: one record, stable aliases. However, the database is
rewritten on every run, and the report says `applied` where it should say
`already_matched`. This breaks spec 046 SC-003 and the constitution's
idempotency rule: on a populated database, the second pass over the same
inputs writes nothing. The backlog tracks it as TD-069.

## Clarifications

### Session 2026-12-10

- Q: When a merge operation is removed from the curation file, what happens to
  the old merged horizon_id? → A: If a source still describes the record, it
  exists again with its old horizon_id, which stops being an alias. If no
  source describes it, the old id stays an alias of the kept record.
- Q: When the kept record and the merged record's source give different values
  for the same field, which wins? → A: The kept record's value wins. The
  merged record's value only fills an empty field, and lists (emails, links)
  are joined. This is the same rule as the curation merge of spec 046.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A curated merge holds on the next run (Priority: P1)

A curator joins two records of the same person, organization or research group
in research_hub. The merge reaches this repository in the curation file. After
the first run applies it, every later run with the same sources and the same
file keeps the two records joined from the start. No run creates the merged
record again, and the report says the merge already matched.

**Why this priority**: This is the defect. Until it is fixed, every weekly run
rewrites the database for each merge. The report also tells research_hub that
a correction was applied again when nothing changed.

**Independent Test**: Run the pipeline twice on the same sources with a
curation file that has one person merge, one organization merge and one
research group merge. The second run reports `already_matched` for the three
merges, and the database is identical before and after it.

**Acceptance Scenarios**:

1. **Given** a merge applied by an earlier run, **When** the next run ingests
   the same sources, **Then** the merged record is not created again and its
   source data lands on the kept record.
2. **Given** a merge applied by an earlier run and unchanged sources, **When**
   the curation step runs, **Then** the merge reports `already_matched` and
   the run writes no row, no merge log entry and no alias change for it.
3. **Given** the merged record's source data (for example, a project or an
   advisorship that names "Karin Satie Komatti"), **When** the next run
   ingests it, **Then** that link ends on the kept record (Karin Satie Komati),
   as it does after the merge today.

---

### User Story 2 - A rebuild gives the same result (Priority: P2)

The maintainer rebuilds the database from scratch, for example after a rule
version change. With the same sources and the same curation file, the rebuild
gives the same entities, horizon_ids and aliases as the incremental database.

**Why this priority**: The constitution requires that a rebuild match the
incremental database. A fix that only works on a populated database would fail
the next rebuild.

**Independent Test**: Run the pipeline on a fresh database with the sample
curation file. Then compare its entities, horizon_ids and aliases with those of
the incremental database built by User Story 1.

**Acceptance Scenarios**:

1. **Given** a fresh database and a curation file with merges, **When** the
   run ends, **Then** each merge reports `applied`, the exports hold one record
   per merge, and each merged id is an alias of the kept one with reason
   `merge`.
2. **Given** that rebuilt database, **When** the same run is repeated, **Then**
   each merge reports `already_matched` and nothing is written.
3. **Given** the incremental database of User Story 1 and the rebuilt one,
   **When** they are compared, **Then** they hold the same entities,
   horizon_ids and aliases.

---

### User Story 3 - A merge removed from the file is undone (Priority: P3)

A curator decides that a merge was a mistake. They remove the operation from
the curation file, through research_hub or by hand. On the next run, the
records are no longer forced together, and the sources decide again whether
they are one record or two.

**Why this priority**: This case is rare, but the curation file is the source
of truth. Removing an operation must take its effect away, and it must never
fail the run.

**Independent Test**: Apply a merge, then run again with the operation removed
from the file. The run does not fail, the records are no longer redirected to
the kept one, and the ids follow the rule in FR-008.

**Acceptance Scenarios**:

1. **Given** a merge applied by an earlier run, **When** the next run reads a
   file without that operation, **Then** the ingestion no longer redirects the
   merged record, and the record exists again if a source describes it.
2. **Given** that run, **When** the ids are published, **Then** the old merged
   horizon_id follows FR-008, and no published id stops resolving.

---

### Edge Cases

- **Merge chains**: A is merged into B, and later B is merged into C. A and B
  resolve to C from the ingestion on, following the resolution rules of
  spec 046.
- **Kept id is an alias**: the kept id became an alias of another record. The
  merge is redirected to that record, as in spec 046 FR-010.
- **Kept record gone**: the kept record no longer exists in any source and has
  no current id. The merge reports `missing_record`, as in spec 046, and the
  merged record is not redirected.
- **Merged record with its own strong identity**: the merged record later gains
  a Lattes id of its own that differs from the kept record's. The curation
  still wins and the record stays joined, as in spec 046. The report shows the
  merge as `already_matched`.
- **Two sources describe the merged record**: for example, SigPesq and CNPq.
  Every source record that matches the merged identity resolves to the kept
  record. None of them creates the merged record again.
- **Same file, changed sources**: a source adds a new record that matches the
  merged identity, such as a new project for "Komatti". The new data lands on
  the kept record. The run writes only that new data, and the merge reports
  `already_matched`.
- **Invalid or unreadable curation file**: the run does not fail. No merge is
  enforced during ingestion, and the report says why, as in spec 046.
- **Personal data**: no log, report or export of this feature holds a CPF or a
  phone number.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Before ingestion writes any record, the run MUST know which
  identities the valid merge operations of the curation file join, and into
  which kept record. The curation file is read with the rules of spec 046;
  invalid operations are not enforced.
- **FR-002**: During ingestion, a source record of a person, an organization or
  a research group whose identity matches a curation-merged identity MUST
  resolve to the kept record. The ingestion MUST NOT create the merged record
  again.
- **FR-003**: The source data of a merged record MUST still be kept. Its links
  (projects, advisorships, group memberships, productions, affiliations) MUST
  end on the kept record, as after a merge in the curation step today. No
  source data is dropped (old data is better than none).
- **FR-003a**: When the kept record and the merged record's source give
  different values for the same field, the kept record's value MUST win. The
  merged record's value MUST only fill an empty field of the kept record, and
  lists such as emails and links MUST be joined. This is the same rule as the
  curation merge of spec 046, so the exports do not change compared with
  today's runs.
- **FR-004**: When a merge already holds, that is, every merged identity
  resolves to the kept record, the curation step MUST report the merge as
  `already_matched` and MUST write nothing for it: no new row, no merge log
  entry and no alias change.
- **FR-005**: A second run with the same sources and the same curation file
  MUST write 0 changes caused by the curation. This fulfils spec 046 SC-003
  for merges.
- **FR-006**: A rebuild from scratch with the same sources and curation file
  MUST give the same entities, horizon_ids and aliases as the incremental
  database.
- **FR-007**: The identity used to match a source record to a merged record
  MUST come only from source data. It never comes from database row ids or
  from processing order.
- **FR-008**: When a merge operation is removed from the curation file, the next
  run MUST stop redirecting its records, and the sources decide again. If a
  source still describes the merged record, it MUST exist again with its old
  horizon_id, and that id MUST stop being an alias. This is the same result a
  rebuild without the merge gives. If no source describes it, the old id MUST
  stay an alias of the kept record. A published id never stops resolving.
- **FR-009**: Merge chains and an alias given as the kept id MUST follow the
  resolution rules of spec 046 (FR-010 there). A record resolves to the final
  kept record from the ingestion on.
- **FR-010**: A merge whose kept record cannot be resolved MUST report
  `missing_record`, as in spec 046, and MUST NOT redirect its merged records.
- **FR-011**: A problem in this feature, such as an unreadable curation file or
  an identity that cannot be matched, MUST NOT fail the run. It is shown in
  the curation report or the run log.
- **FR-012**: Logs, reports and exports produced by this feature MUST NOT hold
  a CPF or a phone number.

### Key Entities

- **Curation merge**: a valid `merge` operation of the curation file. It names
  one kept record and the records joined into it, by horizon_id.
- **Merged identity**: the source identity of a record joined by a curation
  merge, such as a name key, a Lattes id or a CNPq group key. It is what lets
  the ingestion recognise the merged record in later runs.
- **Kept record**: the record that survives the merge. It takes every link and
  the source data of the merged records.
- **Merge outcome**: the per-operation result in `curation_report.json`:
  `applied` when this run joined the records, or `already_matched` when they
  were already joined.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the second run with the same sources and curation file, 100%
  of the valid merges report `already_matched`.
- **SC-002**: On that second run, the database is unchanged by the curation:
  0 rows created, changed or deleted, 0 merge log entries and 0 alias changes.
- **SC-003**: After any run, 0 records exist again whose identity a valid
  curation merge joined into another record.
- **SC-004**: 100% of the source links of merged records end on the kept
  record, and none is lost compared with the run that first applied the merge.
- **SC-005**: A rebuild and an incremental run with the same inputs give
  identical entities, horizon_ids and aliases.
- **SC-006**: 0 runs fail because of this feature, whatever the content of the
  curation file.
- **SC-007**: 0 CPFs or phone numbers in the logs, reports and exports produced
  by this feature.

## Assumptions

- This feature builds on spec 046: the curation file format, its validation,
  the report outcomes and the alias rules stay as they are.
- The entity types that accept `merge` stay the same as in spec 046: person,
  organization and research group. New merge types are TD-067 and out of
  scope.
- The `set_field` overlay is not changed. It already works at export time and
  holds across runs.
- research_hub needs no change. It already reads `already_matched` from the
  report.
- The sample curation file used for validation is a test input and is not
  committed to the main branch, as in spec 046.
- Validation follows the batch rule: two local validations (run twice, then a
  rebuild), then weekly runs on the RafaelDeps fork. Nothing goes to the org
  repository until the maintainer validates it.
- No change to third-party libraries or Docker.

## Out of Scope

- New curated fields or merge types (TD-067).
- Changes to research_hub.
- The `set_field` overlay.
- Automatic duplicate detection that does not come from the curation file.
