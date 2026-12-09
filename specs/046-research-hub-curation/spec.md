# Feature Specification: research_hub curation as a source of truth

**Feature Branch**: `046-research-hub-curation`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "Make the research_hub curation a source of truth for the Horizon data: a correction made by a curator in research_hub (for example, a researcher in the wrong campus) must still hold after every later weekly run of the ETL, including after a database rebuild. research_hub records each correction as an operation and sends a curation file to this repository by Pull Request; the ETL reads that file on every run as a source with priority over Lattes, SigPesq and CNPq. Operations: set_field and merge, keyed by horizon_id, following aliases. Each run reports the outcome of every operation, published with the exports. Constraints: the curation file is a source input (like linkedin.list); a rebuild and an incremental run agree; applying the same file twice writes nothing; a curation never deletes a real record except through merge; no CPF or phone number in the file; nothing goes to the org repository until the manager validates it."

## Context

research_hub (ifesserra-lab/research_hub) is the desktop application the
curators use to fix the Horizon data. Today it edits a copy of the published
export archive, and the weekly run builds that archive again from the sources,
so every correction is lost at the next run.

The numeric `id` of an exported record changes whenever the database is
rebuilt; the ETL rebuilt it three times between 2026-11-23 and 2026-12-03
(rule versions 7, 9 and 10). The stable identity of a record is its
`horizon_id` (for example `person:lattes:0059221043399777`, `campus:alegre`),
published in `horizon_ids_canonical.json`. Retired, rebuilt and merged ids are
published as aliases in `horizon_id_aliases_canonical.json`.

This feature makes a curation file, kept in this repository, one more source
of the weekly run, above Lattes, SigPesq and CNPq. research_hub's side
(recording operations and sending the file) is tracked in issues on its own
repository, written after this specification fixes the contract.

## Clarifications

### Session 2026-12-09

- Q: Which entity types and fields accept `set_field` in this first version? → A: The researcher's campus, a research group's campus, an initiative's campus, a person's name, an initiative's status and an organization's name.
- Q: When the source value changes after a correction (it is neither `old_value` nor `new_value`), what happens? → A: The correction still wins; the report marks the operation `conflict` as a warning for the curator.
- Q: Which entity types accept `merge` in this first version? → A: Person, organization and research group (research_hub is meant to be the highest source of truth for everything; other types come in later versions).
- Q: Where is the curation report published? → A: As one file inside `exports_canonical.zip` (proposed name `curation_report.json`), so research_hub reads it together with the data of the same run.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A field correction survives every run (Priority: P1)

A curator sees in research_hub that a researcher is listed under the wrong
campus. The curator corrects the campus, giving a reason. research_hub sends
the correction in the curation file by Pull Request, and the maintainer merges
it. From the next weekly run on, the exports show the corrected campus, and
they keep showing it after any later run, including a run that rebuilds the
database.

**Why this priority**: It is the reason for the feature: a correction that
holds. It alone already lets curators fix the most visible errors.

**Independent Test**: Put a curation file with one campus correction in the
repository, run the weekly twice (the second one rebuilding the database), and
check the researcher's campus in both exports.

**Acceptance Scenarios**:

1. **Given** a curation file with a valid campus correction for a researcher,
   **When** the weekly runs, **Then** the exported researcher has the corrected
   campus and the run report lists the operation as applied.
2. **Given** the same file and an unchanged source, **When** the weekly runs
   again, **Then** the export still has the corrected campus and the run writes
   nothing new for that correction.
3. **Given** the same file, **When** the database is rebuilt from scratch,
   **Then** the export has the corrected campus, equal to the incremental run.
4. **Given** a correction whose new value the source already gives, **When**
   the weekly runs, **Then** the report lists it as already matching the
   source and nothing changes.

---

### User Story 2 - Two records of the same entity become one (Priority: P2)

A curator finds the same person (or group, initiative, organization) twice
under different spellings and merges them in research_hub, choosing the record
that stays. After the next weekly run, the exports have one record, every link
that pointed to the other record points to the kept one, and the id of the
other record still resolves, as an alias of the kept one.

**Why this priority**: Duplicates are the second most common error, but a
merge changes identities, so it builds on the field correction and carries
more risk.

**Independent Test**: Put a curation file with one merge of two people in the
repository, run the weekly, and check that one person remains, that their
links were joined, and that the other id is an alias with reason "merge".

**Acceptance Scenarios**:

1. **Given** a merge of person B into person A, **When** the weekly runs,
   **Then** the export has A and not B, A has the links B had (without
   repeats), and the alias file maps B's id to A's id with reason "merge".
2. **Given** the same merge, **When** the database is rebuilt, **Then** the
   result is the same as in the incremental run.
3. **Given** a merge whose records are of different entity types, **When** the
   weekly runs, **Then** the operation is reported as invalid and nothing is
   merged.

---

### User Story 3 - The run reports what happened to each correction (Priority: P3)

After each weekly run, the curators (and research_hub, reading the published
report) can see, for every operation in the curation file, whether it was
applied, already matched the source, was applied with a conflict warning (the
source changed after the correction), was invalid, or
pointed to a record that no longer exists.

**Why this priority**: The curators need to know which corrections took effect
and which need a new decision, without checking the exports by hand. It is not
needed for a correction to work.

**Independent Test**: Run the weekly with a curation file that holds one
operation of each outcome and check the published report.

**Acceptance Scenarios**:

1. **Given** a curation file with one operation of each outcome, **When** the
   weekly runs, **Then** the report lists every operation once, with its
   outcome and, when it was not applied, the reason.
2. **Given** a correction whose record id became an alias, **When** the weekly
   runs, **Then** it is applied to the current id and the report shows both
   ids.
3. **Given** a malformed curation file, **When** the weekly runs, **Then** the
   run finishes with its usual result, no operation is applied, and the report
   says why the file was rejected.

---

### Edge Cases

- **No curation file**: the run behaves as today and the report says there was
  no file.
- **Malformed file** (not readable, unknown `format_version`): no operation is
  applied; the run never fails because of it.
- **Invalid operation** (missing field, unknown operation type, unknown entity
  type, field not accepted, `new_value` pointing to a record that does not
  exist): that operation is skipped and reported; the others are applied.
- **Duplicate `op_id`**: both operations are reported as invalid.
- **Two operations on the same field of the same record**: the one with the
  latest `created_at` wins; the other is reported as superseded.
- **Record id became an alias**: the operation follows the alias to the current
  id.
- **Record id retired** (alias with no current id) **or unknown**: reported as
  pointing to a missing record; nothing is applied.
- **Source changed after the correction** (the source value is neither
  `old_value` nor `new_value`): the correction still wins and the report marks
  a `conflict` warning with the new source value (FR-009).
- **Merge chains** (B into A, then A into C): applied in `created_at` order;
  the final record is C and both A and B are aliases of C.
- **Merge of a record into itself**, or a merge that lists the kept record
  among the merged ones: invalid.
- **Merge of a type outside this version** (initiative, article, advisorship
  and the others): invalid, reported; nothing is merged.
- **Personal data**: an operation whose values or reason hold a CPF or a phone
  number is rejected and reported without printing the value.
- **Correction removed from the file**: the next run no longer applies it; the
  field goes back to what the sources give (a merge cannot be undone this way;
  see Assumptions).

## Requirements *(mandatory)*

### Functional Requirements

**Curation file**

- **FR-001**: The repository MUST hold one curation file (proposed path
  `data/curation/horizon_curations.json`) with a `format_version` (1 in this
  feature) and a list of operations. The file is a source input of the run, in
  the same way as the versioned list of Lattes ids.
- **FR-002**: Every operation MUST carry `op_id` (unique in the file), `op`
  (`set_field` or `merge`), `entity_type`, `reason`, `author` and `created_at`
  (UTC date and time). A `set_field` also carries `horizon_id`, `field`,
  `old_value` and `new_value`; a `merge` carries `keep_horizon_id` and
  `merged_horizon_ids`.
- **FR-003**: The run MUST read and validate the file before it applies
  anything. A missing file is not an error. A malformed file, or an invalid
  operation, MUST be reported and skipped, and MUST NOT change the run's
  result.

**Field corrections**

- **FR-004**: A valid `set_field` MUST make the exported value of that field,
  for that record, equal to `new_value` in every later run, above every source
  (Lattes, SigPesq, CNPq).
- **FR-005**: This first version MUST accept `set_field` only for these
  entity types and fields, and reject every other field as invalid:

  | Entity type | Field | `new_value` |
  |---|---|---|
  | `person` (a researcher) | `campus` | a campus `horizon_id` |
  | `research_group` | `campus` | a campus `horizon_id` |
  | `initiative` | `campus` | a campus `horizon_id` |
  | `person` | `name` | the corrected name (text) |
  | `initiative` | `status` | one of the statuses the exports already use |
  | `organization` | `name` | the corrected name (text) |

- **FR-005a**: Correcting a name MUST NOT change the record's `horizon_id`,
  even for records whose id is derived from the name: the export shows the
  corrected name under the same id, in every later run and after a rebuild.
- **FR-006**: A field that refers to another record MUST take that record's
  `horizon_id` as `new_value` (for example `campus:vitoria`). A `new_value`
  that is not an existing record of the expected type is invalid.

**Merges**

- **FR-006a**: This first version MUST accept `merge` only for the entity
  types `person`, `organization` and `research_group`; a merge of any other
  type is invalid.
- **FR-007**: A valid `merge` MUST leave only the kept record in the exports.
  Every link that pointed to a merged record (team members, advisorships,
  group members, authorships, and every other relation) MUST point to the kept
  record, without repeated links.
- **FR-008**: Each merged id MUST be published in the alias file as an alias
  of the kept id, with reason "merge", and keep resolving in every later run.

**Identity and conflicts**

- **FR-009**: When the source value of a corrected field is neither
  `old_value` nor `new_value` (the source changed after the correction), the
  run MUST still apply the correction (the curation wins) and report the
  operation as `conflict`, with the new source value, so the curator can
  review it. A `conflict` is a warning, not a failure: the exported value is
  `new_value`.
- **FR-010**: An operation whose `horizon_id` (or `keep_horizon_id`, or a
  merged id) is now an alias MUST be applied to the id the alias points to; an
  id that is retired or unknown MUST be reported as pointing to a missing
  record, and the operation is not applied.
- **FR-011**: Operations MUST be applied in `created_at` order (then `op_id`),
  so the same file always gives the same result.

**Determinism, idempotency, privacy**

- **FR-012**: A rebuild from the same sources and the same curation file MUST
  give the same exported data as an incremental run. Running twice with the
  same file and unchanged sources MUST write nothing the second time.
- **FR-013**: No curation may delete a real record, except a merged record
  through `merge` (whose id stays as an alias).
- **FR-014**: An operation that holds a CPF or a phone number, in any value or
  in its reason, MUST be rejected; the value MUST never be printed in a log,
  report or export.

**Report**

- **FR-015**: Each run MUST publish, inside `exports_canonical.zip` (proposed
  name `curation_report.json`), a report that lists
  every operation of the file once, with its outcome (`applied`,
  `already_matched`, `conflict` (applied, with a warning), `invalid`,
  `missing_record`, `superseded`), the id it was applied to (after following
  aliases) and, when not applied or in conflict, the reason (for a conflict,
  the current source value). The report also says whether the file was missing or rejected.
- **FR-016**: The weekly summary (log and the run's notice) MUST show the
  number of operations per outcome.

### Key Entities

- **Curation file**: the versioned list of operations a curator approved. One
  per repository; it changes only by Pull Request.
- **Curation operation**: one correction (`set_field`) or one merge (`merge`),
  identified by `op_id`, with its author, date and reason, and the
  `horizon_id` of the records it touches.
- **Curation report**: the outcome of every operation in one run, published
  inside `exports_canonical.zip`, readable by research_hub.
- **Record identity**: the `horizon_id` of a record and its aliases; the only
  way an operation refers to a record.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A campus correction in the curation file shows in the exports of
  the next run, and in 100% of the later runs, including a run that rebuilds
  the database.
- **SC-002**: After a merge, the exports hold exactly one of the merged records
  and 0 links to the others; each other id resolves through the alias file to
  the kept record.
- **SC-003**: A second run with the same curation file and unchanged sources
  writes 0 changes caused by the curation.
- **SC-004**: The report lists 100% of the operations of the file, each with
  exactly one outcome.
- **SC-005**: 0 weekly runs fail because of the curation file, whatever its
  content.
- **SC-006**: 0 CPFs or phone numbers in the logs, reports and exports
  produced by the curation step.

## Assumptions

- The curation file reaches this repository only by Pull Request, reviewed by
  the maintainer; the run trusts the operations that pass validation and does
  not check who the author is.
- research_hub produces the file in the format this specification defines; its
  changes (recording operations, keying them by `horizon_id`, sending the file,
  reading the report) are tracked in issues on its repository.
- A merge cannot be undone by removing it from the file in this first version:
  the merged ids already published stay as aliases (the identity contract
  forbids taking a published id back). Undoing a merge is a later feature.
- An operation is never removed from the file automatically; the curators
  remove obsolete operations by Pull Request.
- The curation file is small (hundreds of operations); reading it does not
  change the duration of the weekly run in any noticeable way.
- Curation of SRC and Egressos data, an operation that deletes a record
  outright, and a review screen in the ETL are out of scope.
- Validation follows the batch rule: two local runs with a sample file that
  covers a campus correction, a merge, an alias, a conflict and an invalid
  operation; then weekly runs on the RafaelDeps fork. Nothing goes to the
  ifesserra-lab repository until the maintainer's manager validates it.
