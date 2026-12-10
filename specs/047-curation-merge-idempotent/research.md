# Research: Curated Merges Hold From Ingestion (TD-069)

All decisions below are grounded in the current code (main `a1910d4`).

## R1. Why the merged record comes back

**Finding**: two mechanisms work together.

1. **The document is processed again.** `DocumentSkip.references_hold`
   (`src/core/logic/document_skip.py`) skips an unchanged document only if
   every name it resolved still resolves to a person with the same reference
   key (`person_reference_key(name)` = `person:h:<hash12(name)>`). The curation
   merge deletes the merged person, for example "Karin Satie Komatti". The key
   recorded by every document that named it is then missing from
   `target_keys()`, so `references_hold` returns False and the document is
   processed again. SigPesq snapshot reports are also reprocessed whenever
   their content changes.
2. **The name finds no match, so a new record is created.**
   `PersonMatcher._match_or_create` (SigPesq) and
   `resolve_or_create_researcher` (Lattes, CNPq) look for the name among the
   persons in the database. The merged name no longer exists, and a strict or
   below-threshold match does not reach the kept name. So step 4 ("Create new
   person") inserts it again. Organizations follow the same path
   (`EntityManager.ensure_organization` compares normalized names and creates
   on a miss), and so do research groups (`ResearchGroupLoader`,
   `InitiativeLinker`).

The curation step (`apply_curation`) then resolves the merged horizon_id to the
recreated row (it is current again, see `HorizonIdAssigner.reconcile`: "the
same source data is back: current again"), merges it again and reports
`applied`. This explains fork run 48383458346 and the org runs 48446844758 and
48464922955.

Spec 046 research R2 assumed that an unchanged source document would be
skipped, so the loser would not come back. Finding 1 shows that this
assumption was wrong.

## R2. Approach: a curated redirect consulted before a record is created

**Decision**: Ingestion consults a **curated redirect** at every point where a
person, an organization or a research group can be created. The redirect maps
each **merged identity** to the **kept record**. A source record whose
identity is a merged identity resolves to the kept record, and no new record
is created.

- The merged identity is the horizon_id the record would get. It is computed
  with the functions that compute it today in `horizon_identity.py`, from the
  source data only:
  - person: `person:h:<hash12(name)>`, and `person:lattes:<id>` when a Lattes
    id is known;
  - organization: `organization:<slug(name)>`;
  - research group: `group:sigpesq:h:<hash12(name)>`, and `group:cnpq:<id>`
    when a CNPq URL is known.
  `hash12` and `slug` normalize case, accents and spacing, so spelling
  variants that normalize the same match.
- The redirect is checked **first**, before email, exact, canonical or fuzzy
  matching. A curation wins over every source (spec 046), and the check is
  exact, so it can never redirect an unrelated name.

**Rationale**:
- The record is never created, so the database does not change and
  `apply_curation` finds the merged id already resolving to the kept record.
  Its existing `already_matched` branch (`current == keep_hid`) then fires and
  writes nothing (FR-004, FR-005).
- The document's reference now records the kept person's key, which exists.
  `references_hold` is True on the next run and the document is skipped
  (fixpoint).
- Links land on the kept record through the normal loader code, with the
  normal "fill empty, join lists" behaviour. Persons have no field claims
  (only initiatives and fellowships do), so FR-003a holds as today.

**Alternatives rejected**:
- *Keep the merged record and only hide it at export time*: the database
  would hold duplicates and every link query would need the merge map. This
  also goes against spec 046 FR-007 (only the kept record remains).
- *Remember merged names in a new table written by `apply_curation`*: this
  creates state that a rebuild must reproduce. It is also a second source of
  truth beside the curation file. The redirect is derived from the file on
  every run instead.
- *Make `references_hold` ignore merged keys*: a skipped document would avoid
  recreating the record, but any change to the document would still recreate
  it. It would also hide real reference changes.
- *Lower the fuzzy threshold*: it would not be exact, and it would affect
  every uncurated name.

## R3. How the kept record is found during ingestion

**Decision**: The redirect resolves `keep_horizon_id` to a row id with the
`horizon_ids` and `horizon_id_aliases` tables already stored in the
persistent database by the previous run's `assign_horizon_ids`. It uses
`CurationIds` (spec 046) for alias and merge-chain resolution. A redirect is
used only if that row still exists, with the same entity type. Otherwise the
merged record is created as today, and `apply_curation` merges it (outcome
`applied`).

**Rationale**:
- The kept record already exists in a populated database. `HorizonIdAssigner.
  derive()`, used by `apply_curation`, takes minutes, and running it at the
  start of every ingestion phase would multiply that cost. The stored tables
  are what the last run published.
- In a rebuild the tables are empty at the start, so nothing is redirected.
  The merged record is created and `apply_curation` merges it in the same
  run, which gives the result spec 046 already validates (US2, scenario 1).
  The second run of the rebuilt database then redirects (US2, scenario 2).
- Constitution rule 2: the match key (the merged identity) comes only from
  source data. The stored row id is only the address of the target, never a
  key, and it is checked against the live table before use.
- Constitution rule 4: the stored ids are read only to find which row a
  published id names. They never supply entity data.

**Alternatives rejected**: deriving the ids in memory at each phase (cost);
resolving the kept record by name (not stable when the kept name changes).

## R4. Where the redirect is built and how it reaches the loaders

**Decision**: There are two parts:
- A pure resolver `CurationRedirect` in `src/core/logic/curation_redirect.py`.
  It is built from the parsed curation file (`parse_curations`), the stored id
  rows and the alias rows. Its method is `lookup(entity_type, candidate_ids)
  -> Optional[row_id]`.
- A loader `load_curation_redirect(db_path, curation_path)` in
  `src/flows/curation_redirect.py`. It reads the file and the two tables once
  per process and caches the result.

Each ingestion flow builds the redirect at its start and passes it to the
matchers, as `PersonMatcher`, `researcher_resolution` and `EntityManager` take
their other collaborators. A process-level default keeps the call sites that
are created deep inside strategies working, so that no constructor chain has
to change.

**Rationale**: Principle I (logic in `src/core/logic`, I/O in flows and
adapters). The weekly runs each phase as its own process (`app.py`), so each
phase builds the redirect once.

**Inventory** (grep of every `create_person`, `create_researcher`,
`create_university` and `create_research_group` call, and of raw inserts, on
main `a1910d4`). There are five sites:
- persons: `PersonMatcher._match_or_create` and
  `resolve_or_create_researcher`, the only caller of
  `create_researcher_with_resume_fallback`;
- organizations: `EntityManager.ensure_organization`;
- research groups: `ResearchGroupLoader` (SigPesq) and `InitiativeLinker`.

Not changed:
- `SigPesqOrganizationStrategy` only ensures the fixed IFES organization.
- The CNPq sync never creates a group.
- The raw `INSERT INTO researchers (id)` statements add the researcher row of
  a person that already exists.

The full table is in contracts/curation-redirect.md section 3.

## R5. A merge removed from the file (FR-008)

**Decision**: No new code beyond R2. The redirect is derived from the current
file only, so a removed operation stops redirecting. The source creates the
record again. On assignment, `HorizonIdAssigner.reconcile` already treats an
alias whose id is current again as current ("the same source data is back"),
so the old id becomes current and stops being an alias. If no source creates
it, the alias stays.

**Check in tests**: the `horizon_merge_log` row of the removed curation merge
stays. It must not move the revived id back to the kept record.
`_apply_merges` only acts on the winner's row. A test covers this case.

## R6. Fixpoint measurement and the first run after deployment

**Decision**: idempotency is measured as in spec 021. Take a database
fingerprint (row counts and a content hash per table, plus `horizon_merge_log`
and alias rows) before and after the second run with the same inputs.

**Note**: the **first** run with this feature on a database that already has
the 046 merges still processes again the documents whose references point to
a merged key. Their recorded reference moves to the kept key, which is a
one-time write. The fixpoint is measured from the run after that, as SC-001
and SC-002 state ("second run with the same inputs").

## R7. Rule version and data migration

**Decision**: no change to `HORIZON_RULE_VERSION` (stays 10) and no
migration. The id rules for uncurated data are unchanged, and the redirect
only acts when the curation file asks for a merge. No schema change.

## R8. Failure isolation and observability

**Decision**: when the redirect cannot be built (no file, an invalid file,
tables missing), it is empty. Ingestion runs as today, `apply_curation` keeps
doing the merges, and the run never fails (FR-011). Each phase logs one line
with the number of redirect entries and redirects used, per entity type. The
line holds no names, so no personal data is logged (FR-012).
