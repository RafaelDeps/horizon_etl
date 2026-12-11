---

description: "Task list for spec 047: curated merges hold from ingestion (TD-069)"
---

# Tasks: Curated Merges Hold From Ingestion (TD-069)

**Input**: Design documents from `specs/047-curation-merge-idempotent/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md,
contracts/curation-redirect.md, quickstart.md

**Tests**: requested. The spec acceptance asks for a second run that writes
nothing, and the plan works tests first for every call site (contract
section 3). Each test task is written first and must fail before its
implementation task.

**Organization**: tasks are grouped by user story, so each story can be
implemented and tested on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1, US2 or US3 (spec.md)

---

## Phase 1: Setup

**Purpose**: a known starting point.

- [X] T001 Record the starting point in this file, under this task. No code change.
  - Record the branch and commit: `git log --oneline -1` (expected `047-curation-merge-idempotent`, based on main `a1910d4`).
  - Run the full suite before any change: `.venv/bin/python -m pytest -q > logs/pytest_047_before.log 2>&1`. Record passed, skipped and failed. A test that already fails is listed here and is not this spec's work.
  - Record the flake8 count: `.venv/bin/python -m flake8 src tests | wc -l`.
  - Result: branch `047-curation-merge-idempotent` at main `a1910d4`; full suite before any change: 2199 passed, 10 skipped, 0 failed in 8m40 (logs/pytest_047_before.log; the run collected the tests before the first code change of this spec); flake8 on `src tests`: 536.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: the pure resolver, the process-level accessor and the loader
that every call site uses. No call site changes yet.

**⚠️ CRITICAL**: no story starts before this phase is done.

- [X] T002 [P] Write the resolver tests in tests/test_curation_redirect.py, one test per row of contracts/curation-redirect.md section 1. Build the inputs in memory:
  - use `parse_curations` from src/core/logic/curation_rules.py on a JSON text;
  - id rows are dicts `{"entity_type", "entity_id", "horizon_id"}`, as returned by `IHorizonIdStore.current_ids()`;
  - alias rows are dicts `{"alias_horizon_id", "horizon_id", "reason"}`;
  - `row_exists` is a callable `(entity_type, row_id) -> bool`.

  Cases:
  - a person merge `keep=person:lattes:1` and `merged=[person:h:aaa]`, with `person:lattes:1` stored as person row 10: `lookup("person", ["person:h:aaa"]) == 10`;
  - the same, with the candidate list `["person:h:zzz", "person:h:aaa"]`: the result is 10 (any candidate);
  - a candidate that is an alias whose target is the merged id: the result is 10;
  - a chain where `person:h:aaa` merges into `person:h:bbb` (created earlier) and `person:h:bbb` merges into `person:lattes:1` (created later): `lookup("person", ["person:h:aaa"]) == 10`;
  - the kept id unknown, retired (alias with `horizon_id: null`) or stored with another `entity_type`: `None`;
  - `row_exists` returns False for row 10: `None`;
  - an invalid operation (for example a merge into itself) and a `superseded`/`set_field` operation: no entry, so `None`;
  - an organization merge `keep=organization:ufes` and `merged=[organization:universidade-federal-do-espirito-santo-ufes-brasil]`, and a research group merge `keep=group:cnpq:X` and `merged=[group:sigpesq:h:ccc]`: each resolves only for its own entity type. A person lookup with an organization id gives `None`;
  - a merged id equal to the kept id gives no entry;
  - an empty file, no file (`parse_curations(None)`) and no id rows: every lookup is `None`, and `counts()` is all zero;
  - `counts()` reports `entries` per type and `used` grows by one per successful lookup;
  - `lookup` never raises: `None` or a non-list candidate list gives `None`.
- [X] T003 [P] Write tests in tests/test_curation_redirect.py for the candidate helpers (contract section 1, data-model.md section 1 table). Each must equal the id `horizon_identity` gives:
  - `person_candidates(name, lattes_id=None)`: `["person:h:" + hash12(name)]`, plus `"person:lattes:<id>"` when a 16-digit id is given. The `person:h:` part equals `person_decision({"id": 1, "name": name, "cnpq_url": None}).candidates[0]`. Case and accent variants of the same name give the same id;
  - `organization_candidates(name)`: `["organization:" + slug(name)]`, equal to `reference_decision("organization", {"id": 1, "name": name}).horizon_id`;
  - `research_group_candidates(name, cnpq_url=None)`: `["group:sigpesq:h:" + hash12(name)]`, plus `"group:cnpq:<id>"` when `cnpq_group_id_from_url(cnpq_url)` gives one, equal to `research_group_decision(...)`;
  - empty or blank names give `[]` (no lookup).
- [X] T004 Implement src/core/logic/curation_redirect.py (pure: no file or database access) until T002 and T003 pass:
  - `class CurationRedirect` with `build(parse, id_rows, alias_rows, row_exists)` as a classmethod, `lookup(entity_type, candidate_ids) -> Optional[int]` and `counts() -> dict`, following data-model.md section 1:
    - take `parse.operations` (only the valid, ordered ones);
    - resolve `keep_horizon_id` and each merged id with `CurationIds` from src/core/logic/curation_rules.py, built from the id rows (map `entity_id` to the `id` key that `CurationIds` reads, or extend its row reader for `entity_id`, which it already accepts) and the alias rows;
    - call `register_merge(kept, merged)` after each operation, so chains follow;
    - keep an entry only when the kept id resolves to the operation's `entity_type` (mapping the stored type `research_group`, and `team` if the store uses it, consistently) and `row_exists` is True;
    - register every merged id, and every alias id whose target is a merged id, as a key of that entry;
  - the candidate helpers `person_candidates`, `organization_candidates` and `research_group_candidates`, built only with `hash12`, `slug` and `cnpq_group_id_from_url` from src/core/logic/horizon_identity.py;
  - a process-level accessor: `set_active_redirect(redirect)`, `active_redirect() -> CurationRedirect` (an empty resolver when none was set) and `clear_active_redirect()` for tests.
- [X] T005 [P] Write loader tests in tests/test_curation_redirect.py for `load_curation_redirect(db_path, curation_path)`, using the `db` fixture pattern of tests/test_curation_merge.py (a small SQLite database with `persons`, `organizations`, `teams`, `horizon_ids` and `horizon_id_aliases`):
  - a stored kept person and a file with one person merge give one entry and `lookup` returns the kept row;
  - a missing file, a non-JSON file, a database without the `horizon_ids` table and a nonexistent database path each give an empty resolver, log one warning and never raise;
  - the log line that `log_curation_redirect_counts()` writes holds counts only. Assert that no person name of the fixture appears in it;
  - a second call in the same process with the same arguments returns the cached resolver and opens the file only once (monkeypatch `open` or count reads).
- [X] T006 Implement src/flows/curation_redirect.py until T005 passes:
  - `CURATION_PATH` is imported from src/flows/maintenance/apply_curation.py;
  - `load_curation_redirect(db_path=None, curation_path=CURATION_PATH) -> CurationRedirect`:
    - read the file text (`None` when missing);
    - read `current_ids()` and `current_aliases()` through the existing `HorizonIdStore` adapter of src/adapters/database/horizon_id_store.py;
    - `row_exists` is a primary-key query on `persons`, `organizations` or `teams`;
    - build with `CurationRedirect.build`, cache per (db_path, curation_path), and return an empty resolver on any exception with one `logger.warning` that names the exception type only;
  - `activate_curation_redirect(db_path=None, curation_path=CURATION_PATH)` loads the resolver and calls `set_active_redirect`;
  - `log_curation_redirect_counts(phase)` writes one line in the format of contract section 5.

**Checkpoint**: the resolver is tested on its own, and no ingestion behaviour has changed yet.

---

## Phase 3: User Story 1 - A curated merge holds on the next run (Priority: P1) 🎯 MVP

**Goal**: no ingestion path creates a record that a valid curation merge
joined into another record. The next run's curation step reports
`already_matched` and writes nothing for the merge.

**Independent Test**: run the ingestion code twice on a small database with
one person, one organization and one research group merge. The second run
reports `already_matched` for each, and the database fingerprint is unchanged.

### Tests for User Story 1 ⚠️

> Write these tests first and make sure they fail before T013–T018.

- [X] T007 [P] [US1] Test `PersonMatcher` in tests/test_curation_redirect_sites.py:
  - set an active redirect where `person:h:<hash12("Karin Satie Komatti")>` maps to the row of an existing person "Karin Satie Komati";
  - `match_or_create("Karin Satie Komatti")` returns that person and does not call `person_controller.create_person` (use a fake controller that records calls, as in tests/test_person_matcher.py);
  - a second call hits the cache;
  - with no active redirect, the same call creates a person, which is today's behaviour;
  - inside a `DocumentSkip` document, the recorded reference outcome is `person_reference_key("Karin Satie Komati")`, so the document holds on the next run.
- [X] T008 [P] [US1] Test `resolve_or_create_researcher` (src/core/logic/researcher_resolution.py) in tests/test_curation_redirect_sites.py:
  - a merged name, and a merged Lattes id given as `identification_id`, each return the kept researcher;
  - `create_researcher_with_resume_fallback` is not called (monkeypatch it to fail the test if called);
  - a name that is not merged follows today's path.
- [X] T009 [P] [US1] Test `EntityManager.ensure_organization` (src/core/logic/entity_manager.py) in tests/test_curation_redirect_sites.py:
  - the merged name "Universidade Federal do Espí­rito Santo, UFES, Brasil" returns the kept organization id;
  - `uni_controller.create_university` is not called;
  - a name that is not merged still finds or creates as today.
- [X] T010 [P] [US1] Test the two research group sites in tests/test_curation_redirect_sites.py:
  - `ResearchGroupLoader` (src/core/logic/research_group_loader.py, the branch that calls `rg_ctrl.create_research_group`) returns or uses the kept group for a merged group name or CNPq URL, and does not create one;
  - `InitiativeLinker` (src/core/logic/initiative_linker.py, the branch that calls `rg_controller.create_research_group`) does the same.
  Use fakes for the controllers, as in the existing tests of these modules.
- [X] T011 [US1] Write the two-run idempotency test in tests/test_curation_merge.py, using its `db` fixture:
  1. Set up a database with a kept person and a merged person, each with one link; a kept organization and a merged organization; and a kept group and a merged group. Store their ids with the merged ids as current, as `assign_horizon_ids` would.
  2. Apply the merges with `apply_curation_merges` (outcome `applied`). Then store the ids again, with the merged ids as aliases with reason `merge`, as `assign_horizon_ids` would.
  3. Simulate the next run's ingestion: activate `load_curation_redirect` and call each changed call site with the merged names, as the loaders do.
  4. Run `apply_curation_merges` again. Every merge is `already_matched`.
  5. A fingerprint of every table (row count and a hash of the sorted rows), including `horizon_merge_log` and `horizon_id_aliases`, is equal before step 3 and after step 4.
- [X] T012 [P] [US1] Test `DocumentSkip.references_hold` (src/core/logic/document_skip.py) in tests/test_document_skip.py: a document whose reference outcome is the kept person's key holds after the merged person is deleted, which is what T007's recorded reference gives.

### Implementation for User Story 1

- [X] T013 [P] [US1] In src/core/logic/person_matcher.py `_match_or_create`, before step 1 (email):
  - `redirect = active_redirect()`;
  - `row = redirect.lookup("person", person_candidates(name))`;
  - when `row` is found, load the person with the matcher's `person_controller.get_by_id(row)`, cache it under `name` (`_cache_name`), register the email, count `self._stats["curation"]` and return it;
  - if the person cannot be loaded, go on with today's steps. No other change. T007 passes.
- [X] T014 [P] [US1] In src/core/logic/researcher_resolution.py `resolve_or_create_researcher`, before `resolve_researcher_by_name`:
  - look up `person_candidates(name, identification_id)`;
  - when found, return the kept researcher, taken from `all_researchers` by id or else loaded with `researcher_ctrl.get_by_id(row)`, and record the reference with `_record_reference(normalize_participant_name(name), kept)`;
  - otherwise use today's path. T008 passes.
- [X] T015 [P] [US1] In src/core/logic/entity_manager.py `ensure_organization`, before the name scan: look up `organization_candidates(name)` and return the kept organization id when found and present in `uni_controller.get_all()`. Otherwise use today's path. T009 passes.
- [X] T016 [P] [US1] In src/core/logic/research_group_loader.py and src/core/logic/initiative_linker.py, before each `create_research_group`: look up `research_group_candidates(name, cnpq_url)` and use the kept group (loaded with the module's group controller by id) when found. Otherwise use today's path. T010 passes.
- [X] T017 [US1] Activate the redirect at the start of each ingestion flow, and log its counts at the end:
  - call `activate_curation_redirect()` first and `log_curation_redirect_counts("<phase>")` last (in a `finally`) in:
    - `ingest_sigpesq_flow` (src/flows/sigpesq/all.py);
    - `sync_cnpq_groups_flow` (src/flows/cnpq/groups.py);
    - `ingest_lattes_projects_flow` (src/flows/lattes/projects.py);
    - `ingest_lattes_advisorships_flow` (src/flows/lattes/advisorships.py);
    - `enrich_projects_flow` (src/flows/sigpesq/enrich_projects.py);
  - a failure in either call must never stop the flow (both already never raise; keep it that way);
  - add a test in tests/test_curation_redirect_sites.py that each flow module imports and calls both functions (monkeypatch them, then run the flow with its heavy steps monkeypatched, as the existing flow tests do, or assert the calls through a small wrapper).
  - Done with one decorator, `with_curation_redirect(phase)` in src/flows/curation_redirect.py, placed under `@flow` on the five flows: it activates the redirect before the body and logs the counts in a `finally`. The tests check the wrapper and that each flow's function is wrapped.
- [X] T018 [US1] Run T007–T012 and the existing suites of the touched modules until all pass: tests/test_person_matcher.py, tests/test_person_matcher_index.py, tests/test_researcher_resolution_cache.py, tests/test_entity_manager_dedup.py, tests/test_cnpq_sync.py, tests/test_document_skip.py, tests/test_curation_merge.py, tests/test_apply_curation_flow.py and tests/test_curation_redirect*.py.

**Checkpoint**: US1 works on its own. A merge that already holds is never
recreated and reports `already_matched`, and the second run writes nothing.

---

## Phase 4: User Story 2 - A rebuild gives the same result (Priority: P2)

**Goal**: a fresh database with the same sources and curation file gives the
same entities, horizon_ids and aliases as the incremental one.

**Independent Test**: build the same small dataset twice, incrementally and
from scratch, and compare entities, horizon_ids and aliases.

- [X] T019 [US2] Write the rebuild test in tests/test_curation_merge.py:
  1. On a fresh database (empty `horizon_ids`), the redirect is empty (`counts()` all zero). The ingestion creates the merged records, and `apply_curation_merges` reports `applied`.
  2. After the ids are stored, a second pass reports `already_matched` and leaves the fingerprint unchanged.
  3. The persons, organizations and teams (names and links) and the stored horizon_ids and aliases equal those of T011's incremental database at the same point. Compare by horizon_id, never by row id.
- [X] T020 [US2] Make T019 pass. Expected: no code change beyond US1, because research R3 says a rebuild starts with an empty redirect. If a difference shows, fix it in src/core/logic/curation_redirect.py or src/flows/curation_redirect.py, and record the cause under this task.
  - Result: no code change. T019 passes with the US1 code: a fresh database has no stored ids, so the redirect is empty and the curation step merges as in spec 046.

**Checkpoint**: US1 and US2 both pass.

---

## Phase 5: User Story 3 - A merge removed from the file is undone (Priority: P3)

**Goal**: removing a merge operation stops its redirect. The record exists
again with its old horizon_id, and that id stops being an alias (FR-008).

**Independent Test**: apply a merge, remove it from the file and run again,
then check the record and its id.

- [X] T021 [P] [US3] Test in tests/test_curation_redirect.py: building the redirect from a file without the operation gives `None` for the formerly merged id, even though the stored aliases still map it to the kept id.
- [X] T022 [US3] Test in tests/test_apply_curation_flow.py, after the T011 setup with the person merge applied:
  - remove the operation from the file, run the simulated ingestion (the name creates a new person), and run the id assignment with `HorizonIdAssigner` (`derive` and `reconcile`, as `apply_curation._current_ids` does, then the store's `replace_current` and `upsert_aliases`, as `assign_horizon_ids` does);
  - the new person's horizon_id is the old merged id, which is no longer in the current aliases;
  - the kept person keeps its id;
  - the curation's `horizon_merge_log` row (with `pinned_horizon_id`) does not move the revived id back (research R5);
  - a published id never stops resolving.
  - Placed in tests/test_horizon_id_assigner.py (`test_a_removed_curation_merge_gives_the_old_id_back`), where the assigner fixtures (`db_a`, `_merge_pinned`, `_assign`) already exist.
- [X] T023 [US3] Make T021 and T022 pass. If `_apply_merges` in src/core/logic/horizon_id_assigner.py pulls the revived id back, change it only for a pinned merge log row whose operation is no longer in the file, and record the change under this task. Expected: no change.
  - Result: no code change. `HorizonIdAssigner.reconcile` makes the revived id current again, and the pinned merge log row does not pull it back.

**Checkpoint**: all three stories pass.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T024 [P] Update docs/backlog.md:
  - TD-069 becomes "Status: Done (spec 047)". Give one sentence on the cause, research R1: the merged record's documents are processed again because their reference is gone, and the matcher recreates the name. Give one sentence on the fix, the curated redirect.
- [X] T025 [P] Add a paragraph to docs/operations/automation.md, in the curation section, saying that merges hold from the ingestion on and that the phase logs show `curation redirect: … used=N`.
- [X] T026 Run black 24.10.0 and isort 5.13.2 on the changed and new .py files, and critical flake8 (`.venv/bin/python -m flake8 --select=E9,F63,F7,F82`) on them. The flake8 count from T001 must not grow.
  - Result: black 24.10.0 and isort 5.13.2 applied to the 17 changed files (src/core/logic/entity_manager.py was not black-clean before this spec, so it also got unrelated whitespace fixes); critical flake8 0; flake8 on `src tests` 535 (536 before).
- [X] T027 Run the full suite: `.venv/bin/python -m pytest -q > logs/pytest_047_after.log 2>&1`. Compare it with T001: no new failure. Record the result under this task.
  - Result: 2253 passed, 10 skipped, 0 failed in 7m35 (logs/pytest_047_after.log): the 2199 tests of T001 plus 54 new ones; no new failure.
- [ ] T028 Local validation, run 1 and run 2 (quickstart.md section 3, steps 1–2). Ask the maintainer before running the weekly. First back up `db/horizon.db` and `data/` to a restorable copy. Record the curation report counts, the redirect log lines and the database fingerprint comparison under this task.
- [ ] T029 Local validation: rebuild and removed merge (quickstart.md section 3, steps 3–5). Ask the maintainer before running. Record the results under this task, and restore the curation file afterwards.
- [X] T030 Fork validation: two weekly runs on `047-curation-merge-idempotent` in the RafaelDeps fork (quickstart.md section 4). Ask the maintainer before dispatching. Record the run ids and the checks of quickstart.md section 3, steps 1–2, under this task. Nothing goes to the org repository until the maintainer validates it.
  - Result: run 1 = 48571086735 (new branch, so a full rebuild with id history from the zip): success; curation report 21 operations, all applied (17 set_field + 4 person merges); redirect entries=0 in every phase, as expected on an empty database.
  - Result: run 2 = 48590252418 (persistent database): success; merges {'already_matched': 4}, report counts applied 17 (set_field overlay, applied at export time on every run), already_matched 4, no conflict/invalid/missing_record/superseded; redirect person entries=5 in every phase, used=5 in lattes_projects (the phase whose sources carry the merged names); no merged name created again ("Komatti" absent from the log). Aliases 15260 on both runs, merge reason 31 on both runs (no merge alias change); the "4 new" aliases of run 2 come from source changes between runs (entities 78468 -> 78470), not from curation.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependency.
- **Foundational (Phase 2)**: after Setup. Blocks every story.
  - T002, T003 and T005 are tests and run in parallel.
  - T004 comes after T002 and T003.
  - T006 comes after T004 and T005.
- **US1 (Phase 3)**: after Phase 2.
- **US2 (Phase 4)**: after US1 (it compares with T011's database).
- **US3 (Phase 5)**: after Phase 2. T022 uses the T011 setup, so it comes after T011.
- **Polish (Phase 6)**: after the stories.
  - T028–T030 run in order, each with the maintainer's go-ahead.

### Within User Story 1

- Tests T007–T012 first, and they must fail.
- T013–T016 touch different files and run in parallel.
- T017 after T013–T016.
- T018 last.

### Parallel Opportunities

- Phase 2: T002, T003 and T005.
- US1 tests: T007, T008, T009, T010 and T012 (T011 shares tests/test_curation_merge.py with T019).
- US1 implementation: T013, T014, T015 and T016.
- Polish: T024 and T025.

---

## Parallel Example: User Story 1

```bash
# Tests first (different test functions; T007–T010 share one new file, so write them in one pass):
Task: "T007–T010 call-site tests in tests/test_curation_redirect_sites.py"
Task: "T012 references_hold test in tests/test_document_skip.py"

# Then the call sites, one file each:
Task: "T013 PersonMatcher in src/core/logic/person_matcher.py"
Task: "T014 resolve_or_create_researcher in src/core/logic/researcher_resolution.py"
Task: "T015 ensure_organization in src/core/logic/entity_manager.py"
Task: "T016 group sites in src/core/logic/research_group_loader.py and src/core/logic/initiative_linker.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1, then Phase 2.
2. Phase 3 (US1). Stop and check that the second run is `already_matched` and writes nothing. This closes TD-069 for the weekly.

### Incremental Delivery

1. US1 is the defect fix.
2. US2 proves the rebuild rule of the constitution. It is expected to need no code.
3. US3 covers undoing a merge. It is expected to need no code beyond tests.
4. Polish and validation: two local runs plus a rebuild, then the fork.

---

## Notes

- Commit only at the end of the spec (maintainer's rule). Do not run the optional speckit commit hooks.
- No change to third-party libraries or Docker.
- Never print a CPF or a phone number. The redirect log line holds counts only.
- Each test task must fail before its implementation task.
