# Implementation Plan: Curated Merges Hold From Ingestion (TD-069)

**Branch**: `047-curation-merge-idempotent` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/047-curation-merge-idempotent/spec.md`

## Summary

A curation merge (spec 046) deletes the merged record. On the next run, every
source document that named the merged record is processed again, because its
recorded reference is gone (`DocumentSkip.references_hold`). The matcher finds
no record with that name and creates it again, so `apply_curation` merges it
again and reports `applied` (research R1).

The fix is a **curated redirect**, consulted by every ingestion call site that
can create a person, an organization or a research group, before any other
matching. It maps each merged identity to the kept record:
- The merged identity is the horizon_id the record would get, computed from
  its source data.
- The kept record is found through the ids stored by the last run.

A redirected record is never created. Its links land on the kept record with
the normal matching rules, and `apply_curation` finds the merge already holding
(`already_matched`, no write). The redirect is derived from the curation file
on every run, so removing an operation undoes its effect (research R2–R5).
There is no schema change and the rule version does not change.

## Technical Context

**Language/Version**: Python 3.12 (CI 3.12.16)

**Primary Dependencies**: Prefect 3 (flows), SQLAlchemy and sqlite3, loguru.
Existing modules used:
- curation: `curation_rules` (`parse_curations`, `CurationIds`),
  `curation_merge`;
- identity: `horizon_identity` (`hash12`, `slug`, `person_reference_key`),
  `horizon_id_store` (`current_ids`, `current_aliases`);
- matching: `person_matcher`, `researcher_resolution`, `entity_manager`,
  `research_group_loader`, `initiative_linker`, the CNPq sync strategy.

No new dependency.

**Storage**: SQLite `db/horizon.db` (persistent). No schema change, no
migration. The `horizon_ids` and `horizon_id_aliases` tables are read only.

**Testing**: pytest.
- Unit tests of the resolver.
- One test per call site: a merged identity creates nothing and returns the
  kept row.
- A two-run idempotency test on a small database: second run
  `already_matched`, database fingerprint unchanged.
- A removed-merge test: the old id becomes current again.

**Target Platform**: GitHub Actions weekly (`weekly-etl.yml`) and local
`make weekly-flows`.

**Project Type**: ETL pipeline (phases orchestrated by `weekly_orchestrator`).

**Performance Goals**: building the redirect reads the curation file and the
two id tables, about 78,000 and 15,000 rows, once per phase process (under a
few seconds). A lookup is a dictionary access. There is no measurable effect
on the weekly time.

**Constraints**:
- The run never fails because of the redirect (FR-011).
- No names in the redirect log line, and no CPF or phone number anywhere
  (FR-012).
- No third-party library or Docker change.
- Nothing goes to the org repository before the maintainer validates it.

**Scale/Scope**: hundreds of merges expected in the file (4 person merges
today). There are 5 creation call sites to cover (contract section 3).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|---|---|---|
| I. Ports & Adapters | The resolver is pure (`src/core/logic/curation_redirect.py`). File and table reading live in a flow helper (`src/flows/curation_redirect.py`) through the existing `IHorizonIdStore` port. The core matchers receive the resolver as a collaborator. | Pass |
| II. Domain-First | No new entity and no change to `research_domain`. | Pass |
| III. Prefect orchestration | No new phase. The existing ingestion flows build the redirect at their start. | Pass |
| IV. Audit-driven quality | `curation_report.json` keeps one outcome per operation. Each phase logs the redirect entries and uses. | Pass |
| V. LGPD | The log line holds counts only. Operations with personal data stay rejected by the spec 046 parser. | Pass |
| Rule 1–2 (incremental, idempotent; keys from source data) | Merged records are no longer recreated, so the second run writes nothing for a merge. The match key is the source-derived horizon_id. The stored row id is only the target address, checked against the live table. | Pass |
| Rule 3 (re-creatable; rule version) | A rebuild starts with an empty redirect, creates the merged records, and `apply_curation` merges them in the same run, giving the same entities, ids and aliases. The rule version stays at 10 (R7). | Pass |
| Rule 4 (published identity history) | The stored ids and aliases are read only to find which row a published id names. They never supply entity data. | Pass |
| Rule 7 (sources of truth) | The redirect is derived from the curation file, a source input, on every run. It is not stored and does not come from an ETL artifact. | Pass |
| Development workflow | Spec kit and tests first per contract. Two local runs plus a rebuild, then the fork. | Pass |

Re-check after Phase 1: unchanged, all pass. No complexity to justify.

## Project Structure

### Documentation (this feature)

```text
specs/047-curation-merge-idempotent/
├── plan.md                      # This file
├── research.md                  # Phase 0 (R1–R8)
├── data-model.md                # Phase 1
├── quickstart.md                # Phase 1
├── contracts/
│   └── curation-redirect.md     # Phase 1: resolver, loader, call sites, effects
├── checklists/requirements.md   # /speckit-specify
└── tasks.md                     # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
src/core/logic/curation_redirect.py       # new, pure: CurationRedirect (build,
                                          #   lookup, counts)
src/flows/curation_redirect.py            # new: load_curation_redirect (file +
                                          #   id tables, cached per process,
                                          #   never raises) and the log line
src/core/logic/person_matcher.py          # consult the redirect before step 1
src/core/logic/researcher_resolution.py   # consult it in resolve_or_create_researcher
src/core/logic/entity_manager.py          # consult it in ensure_organization
src/core/logic/research_group_loader.py   # before create_research_group
src/core/logic/initiative_linker.py       # before create_research_group
src/flows/sigpesq/*, src/flows/lattes/*,  # build the redirect at the flow start
  src/flows/cnpq/* (ingestion flows)      #   and log its counts at the end
docs/backlog.md                           # TD-069 → Done; spec 046 R2 note
docs/operations/automation.md             # one paragraph: merges hold from ingestion

tests/test_curation_redirect.py           # contract section 1 (resolver)
tests/test_curation_redirect_sites.py     # contract section 3 (every call site)
tests/test_curation_merge.py              # second run already_matched, no write
tests/test_apply_curation_flow.py         # removed merge: old id current again
```

**Structure Decision**: single project, same layout as spec 046: pure rules
in `src/core/logic`, I/O in a flow helper, no new phase. The call sites are
listed in research R4 and contract section 3.

## Implementation notes

1. **Tests first per call site**: the five sites of contract section 3 each
   get a failing test before the change.
2. **Lookup before matching**: in `PersonMatcher._match_or_create`, the
   redirect runs before email, exact, canonical and fuzzy matching. The
   redirected person is cached under the incoming name, so later calls in the
   same phase hit the cache.
3. **Kept row check**: `row_exists` is a cheap query by primary key. A row
   deleted during the run by `consolidate_duplicates` is not an issue, because
   that phase runs after ingestion.
4. **Removed merge**: covered by `HorizonIdAssigner.reconcile` (research R5).
   A test proves that the curation's `horizon_merge_log` row does not pull the
   revived id back.
5. **Docs**: spec 046 research R2 assumed unchanged documents would be skipped.
   A note in `docs/backlog.md` (TD-069 Done) records the real behaviour.

## Complexity Tracking

No violation to justify.
