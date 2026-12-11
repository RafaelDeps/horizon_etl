# Data Model: Curated Merges Hold From Ingestion (TD-069)

This feature has no schema change and no migration. It adds one in-memory
structure, the curated redirect. Everything else is a structure from spec 046
that this feature reads.

## 1. Curated redirect (in memory, built per process)

| Field | Meaning |
|---|---|
| `entity_type` | `person`, `organization` or `research_group` (the merge types of spec 046) |
| `merged_identity` | a horizon_id named in `merged_horizon_ids` of a valid merge, and every id that resolves to it through the stored aliases |
| `kept_horizon_id` | the current id of the kept record, after alias and chain resolution (`CurationIds`) |
| `kept_row_id` | the row of the kept record in the live database |

**Built from**:
- the parsed curation file (`parse_curations`): only operations with no
  outcome (valid merges). Invalid and superseded operations are ignored.
- `horizon_ids` (current ids: `entity_type`, `entity_id`, `horizon_id`) and
  `horizon_id_aliases` (`alias_horizon_id`, `horizon_id`, `reason`), as stored
  by the last `assign_horizon_ids`.

**Rules**:
- Merges are taken in the order of spec 046 FR-011 (`created_at`, then
  `op_id`). After each one, the merged ids point to the kept id
  (`CurationIds.register_merge`). Chains (A into B, then B into C) therefore
  end on C.
- An entry exists only when the kept id resolves to a row of the same entity
  type, and that row exists in the live table. A merge with an unresolved kept
  id gets no entry, so its records are created as today and `apply_curation`
  reports `missing_record` (FR-010).
- A merged identity equal to the kept id is skipped. It is the kept record
  itself.
- Empty when there is no file, the file is rejected or the tables are empty
  (a rebuild).

**Lookup** (`lookup(entity_type, candidate_ids)`): `candidate_ids` are the ids
the record about to be created would get, computed from its source data:

| Entity | Candidate ids |
|---|---|
| person | `person:h:<hash12(name)>`, plus `person:lattes:<id>` when the source gives a Lattes id |
| organization | `organization:<slug(name)>` |
| research group | `group:sigpesq:h:<hash12(name)>`, plus `group:cnpq:<id>` when the source gives a CNPq URL |

It returns the `kept_row_id` of the first candidate found, or nothing.

## 2. Structures read, unchanged

- **Curation file** `data/curation/horizon_curations.json`: format and
  validation of spec 046. Nothing is added to it.
- **`horizon_merge_log`**: written only by `apply_curation` and
  `consolidate_duplicates`, as today. A merge that already holds writes no row
  (FR-004).
- **`curation_report.json`**: same outcomes. A merge whose records the redirect
  kept joined reports `already_matched`.
- **Source document references** (`source_document_references`): a document
  whose name was redirected records the kept person's reference key, so
  `references_hold` is True on the next run.

## 3. State of a curated merge across runs

```text
(file has merge, merged record exists)
        │ apply_curation
        ▼
   merged ──────────────► JOINED (merged id = alias of kept, reason merge)
                             │ next run: ingestion redirects, nothing created
                             │ apply_curation: already_matched, no write
                             ▼
                          JOINED (fixpoint)
                             │ operation removed from the file
                             ▼
   source still has it? ── yes ─► SEPARATE (old id current again, not an alias)
                         └─ no ──► JOINED (old id stays an alias)
```
