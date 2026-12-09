# Data model: research_hub curation as a source of truth

**Feature**: `046-research-hub-curation` | **Date**: 2026-12-09

## 1. Curation file (input, versioned)

`data/curation/horizon_curations.json`, written by research_hub, merged by
Pull Request. Contract: [contracts/curation-file.md](contracts/curation-file.md).

```text
CurationFile
  format_version : int          (must be 1)
  operations     : [Operation]
```

```text
Operation (common)
  op_id       : str   unique in the file (UUID recommended)
  op          : "set_field" | "merge"
  entity_type : "person" | "research_group" | "initiative" | "organization"
  reason      : str   non-empty
  author      : str   non-empty (curator login, not a personal identifier)
  created_at  : str   ISO 8601 UTC ("2026-12-09T14:00:00Z")

SetField (op = "set_field")
  horizon_id  : str
  field       : str   see the table below
  old_value   : str | null   the exported value the curator saw
  new_value   : str

Merge (op = "merge")
  keep_horizon_id    : str
  merged_horizon_ids : [str]  non-empty, distinct, without keep_horizon_id
```

Accepted `set_field` (FR-005):

| `entity_type` | `field` | `new_value` | Exported as |
|---|---|---|---|
| `person` | `campus` | campus `horizon_id` | `researchers_canonical.json[].campus` and every nested campus of that researcher |
| `research_group` | `campus` | campus `horizon_id` | `research_groups_canonical.json[].campus` and nested |
| `initiative` | `campus` | campus `horizon_id` | `initiatives_canonical.json[].campus` and nested |
| `person` | `name` | text | every exported name of that person |
| `initiative` | `status` | a status present in the run's initiatives | every exported status of that initiative |
| `organization` | `name` | text | every exported name of that organization |

Accepted `merge` types (FR-006a): `person`, `organization`,
`research_group`.

### Validation (all at the start of `apply_curation`, again in the export)

| Problem | Outcome |
|---|---|
| no file | report `file: missing`, no operation |
| unreadable JSON, not an object, `format_version` ≠ 1 | report `file: rejected` with the reason, no operation |
| missing or empty required field, unknown `op`/`entity_type`, field not accepted, bad date | `invalid` |
| `op_id` used twice | both `invalid` (`duplicate op_id`) |
| a CPF or phone pattern in any string | `invalid` (`personal data`); the value is never copied |
| `new_value` campus not a known campus id; status not a known status | `invalid` |
| merge of a type outside FR-006a, into itself, or listing the kept id | `invalid` |

## 2. Outcomes (report)

| Outcome | Meaning | Applied? |
|---|---|---|
| `applied` | the run applied the operation | yes |
| `already_matched` | the source value already equals `new_value` (set_field) or the merged ids are already aliases of the kept id (merge) | nothing to do |
| `conflict` | set_field: the source value is neither `old_value` nor `new_value`; the correction still wins | yes, with a warning |
| `invalid` | failed validation | no |
| `missing_record` | an id is unknown or retired | no |
| `superseded` | a later `set_field` on the same record and field | no |

Order of application: `created_at`, then `op_id`.

## 3. Database changes

- `horizon_merge_log` gets a nullable column `pinned_horizon_id` (new
  migration). A curation merge writes `keep_horizon_id` there;
  `_apply_merges` gives that id to the survivor. Automatic merges write
  `NULL` and behave as today.
- No other table changes. `set_field` never writes to the database (research
  R1).

### What a merge moves (inside one transaction per operation)

| Type | Existing code | Links moved |
|---|---|---|
| `person` | `PersonConsolidator.consolidate_pair(winner, loser)` | everything that code already moves (team and advisorship members, emails, education, activities, proficiencies, lineage, authorships) |
| `research_group` | new, following `ReferenceConsolidator` (teams) | `team_members.team_id`, `initiative_teams.team_id`, `group_knowledge_areas.group_id` (no repeats), then the `research_groups` and `teams` rows of the loser |
| `organization` | new | `initiatives.organization_id`, `teams.organization_id`, `organization_persons`, `organizational_units`, `fellowships.sponsor_id`, `advisorships.institution_id`, `initiative_demandantes`, `academic_educations.institution_id`, `professional_activities.organization_id` (link tables without repeats), then the loser row |

Each merge calls `record_merge(conn, entity_type, loser_candidate_ids,
winner_id, pinned_horizon_id=keep_horizon_id)` before deleting the loser.

## 4. Intermediate and output files

| File | Written by | Content |
|---|---|---|
| `data/reports/curation_merge_outcomes.json` | `apply_curation` | outcome of each merge operation and the file status |
| `data/exports/curation_report.json` | `export_canonical` | the final report (contract section 3); goes into `exports_canonical.zip` |

## 5. Lifecycle of one operation

```text
file merged by PR
  → run: parsed → invalid | valid
  valid set_field → resolved (alias followed) → missing_record
                  → source value compared → already_matched | applied | conflict
                  → (later operation on the same field) superseded
  valid merge     → resolved → missing_record | already_matched | applied
operation removed from the file → no longer applied (set_field reverts to the
source; a merge stays, its ids stay aliases)
```
