# Contract: curated redirect during ingestion

This internal contract is between the curation file (spec 046) and the
ingestion phases. The external contract with research_hub
(`specs/046-research-hub-curation/contracts/curation-file.md`) does not
change: same file, same report and same outcomes.

## 1. Resolver (`src/core/logic/curation_redirect.py`, pure)

```text
CurationRedirect.build(parse, id_rows, alias_rows, row_exists) -> CurationRedirect
CurationRedirect.lookup(entity_type, candidate_ids) -> Optional[row_id]
CurationRedirect.counts() -> {entity_type: {"entries": n, "used": n}}
```

| Case | Result |
|---|---|
| a candidate id is a merged id of a valid merge, and the kept row exists | the kept row id |
| a candidate id is an alias whose target is a merged id | the kept row id |
| chain A→B, B→C, candidate is A | C's row id |
| the kept id is unknown, retired or of another entity type | no entry, so `None` |
| the kept row was deleted during this run | `None` (checked with `row_exists`) |
| the operation is invalid, superseded or absent from the file | no entry, so `None` |
| no candidate matches | `None` |

`lookup` never raises. Invalid input gives `None`.

## 2. Loader (`src/flows/curation_redirect.py`)

```text
load_curation_redirect(db_path, curation_path=CURATION_PATH) -> CurationRedirect
```

- It reads the file once and the id tables once per process, then caches the
  result.
- If any part is missing or unreadable, it returns an empty resolver and logs
  one warning without names. It never raises (FR-011).

## 3. Call sites (each must consult the redirect before creating)

This list is the complete inventory on main `a1910d4`: every ingestion path
that inserts a person, an organization or a research group.

| Entity | Call site | Used by | Candidates from |
|---|---|---|---|
| person | `PersonMatcher._match_or_create`, before step 1 (email) | `ProjectLoader` (SigPesq and Lattes projects, advisorships) | name |
| person | `resolve_or_create_researcher`, before `resolve_researcher_by_name` (the only caller of `create_researcher_with_resume_fallback`) | `flows/lattes/projects.py` (researchers, advisors), `SigPesqExcel` strategy, CNPq sync | name; `identification_id` (Lattes id) |
| organization | `EntityManager.ensure_organization`, before the name scan | Lattes education and activities | name |
| research group | `ResearchGroupLoader`, before `create_research_group` | SigPesq groups | name; CNPq URL |
| research group | `InitiativeLinker`, before `create_research_group` | project linking | name |

Paths reviewed and left unchanged:
- `SigPesqOrganizationStrategy` only ensures the fixed IFES organization.
- The CNPq sync updates existing groups and never creates one.
- `PersonConsolidator` and the `INSERT INTO researchers (id)` statements only
  add the researcher row of an existing person.

Each changed site has a test that a merged identity resolves to the kept row
and creates nothing.

When a redirect is used:
- the kept record is returned as if it had been matched. Normal matching
  rules then apply to its fields: fill empty, join lists (FR-003a);
- in a source document, the reference records the kept record's key
  (`person_reference_key(kept.name)` for persons).

## 4. Effects on the run

| Run | Merged record | `apply_curation` outcome | Writes for the merge |
|---|---|---|---|
| fresh database (rebuild), 1st run | created by ingestion | `applied` | merge as today |
| any later run, same file | not created (redirected) | `already_matched` | none |
| first run after this feature, on a 046 database | not created | `already_matched` | only the one-time reference update of the reprocessed documents (research R6) |
| operation removed from the file | created again if a source has it | — (not in the file) | the old id becomes current again |

## 5. Log

At the end of each ingestion phase, one line:
`curation redirect: person entries=N used=M; organization …; research_group …`.
The line holds no names or ids of persons.
