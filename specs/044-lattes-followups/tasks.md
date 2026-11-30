---

description: "Task list for spec 044: Lattes follow-ups (productivity grant and repeated productions)"
---

# Tasks: Lattes follow-ups (productivity grant and repeated productions)

**Input**: Design documents from `/specs/044-lattes-followups/` (plan.md, spec.md, research.md, data-model.md, contracts/productivity-grant.md, contracts/production-matching.md, quickstart.md)

**Tests**: Requested (FR-012). In each story the tests come first and must fail before the implementation task.

**Execution**: strictly sequential, in ID order. Use `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python` (never `uv run`). Fixtures and tests use synthetic data only; print counts, never names or titles. Never stage `data/`, `db/`, `cache/` or zips.

## Format: `[ID] [Story] Description`

No task is marked [P]: the order is the dependency order.

---

## Phase 1: Setup

**Purpose**: confirm the starting point.

- [X] T001 Confirm the branch and baseline: run `git branch --show-current` (expect `044-lattes-followups`) and `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest tests/test_lattes_api_converter.py tests/test_lattes_articles.py tests/test_rule_version_guard.py -q`; all pass before any edit.

---

## Phase 2: Foundational

**Purpose**: nothing blocks the stories beyond Phase 1 (no schema, no new dependency, no shared helper). No tasks.

---

## Phase 3: User Story 1 - Productivity grants show again in the docentes report (P1) MVP

**Goal**: `informacoes_pessoais.bolsa_produtividade` holds the legacy grant text for PQ/DT/"Produtividade..." grants, `""` otherwise.

**Independent Test**: `.venv/bin/python -m pytest tests/test_lattes_api_converter.py -q` passes with the new grant cases.

### Tests for User Story 1

- [X] T002 [US1] In `tests/test_lattes_api_converter.py`, edit `test_d8_header_fields_are_empty` to drop `"bolsa_produtividade"` from its key list (fixture 1 has no BOLSA, so the field is still `""`; add an assertion on it in its own test in T003).
- [X] T003 [US1] In `tests/test_lattes_api_converter.py`, add failing tests importing `_productivity_grant` from `src.core.logic.lattes_api_converter`, built from synthetic dicts per the table in `specs/044-lattes-followups/contracts/productivity-grant.md`: PQ with description and category `C`; DT with category `2`; PQ with empty description and category (standard description, no level); DT with untrimmed description and `1D`; unknown code `XX` with description "Produtividade Exemplo"; `ATP` description with trailing space gives `""`; empty block gives `""`; missing, `None` and string BOLSA give `""`; list `[ATP, PQ/C]` gives the PQ text; non-dict list items skipped.
- [X] T004 [US1] In `tests/test_lattes_api_converter.py`, add a failing end-to-end test: `convert_bundle` on a copy of fixture 1 with a synthetic `estrutura.cvdoc.BOLSA` PQ block puts the text in `informacoes_pessoais.bolsa_produtividade`; the unmodified fixture keeps `""` (so `expected.json` stays valid). Run the file and confirm the new tests fail.

### Implementation for User Story 1

- [X] T005 [US1] In `src/core/logic/lattes_api_converter.py`, add `_STANDARD_GRANTS` (`PQ` and `DT` descriptions from the contract) and `_productivity_grant(cvdoc) -> str` implementing rules 1-5 of `contracts/productivity-grant.md` (use `_text()` for every value, `normalize_text` for the "produtividade" prefix test, first qualifying entry of a list, docstring citing spec 044 D17).
- [X] T006 [US1] In `src/core/logic/lattes_api_converter.py`, make `_personal_info` write `_productivity_grant(cvdoc)` to `bolsa_produtividade` and replace the D8/R12 "always empty" comment with a pointer to D17. Run `.venv/bin/python -m pytest tests/test_lattes_api_converter.py tests/test_lattes_fixtures_synthetic.py -q`; all green.

**Checkpoint**: US1 complete and testable alone; no download or rebuild needed.

---

## Phase 4: User Story 2 - One research production stored once (P1)

**Goal**: productions with equal `normalize_text` title, year and type are one row (lowest id), each author linked once.

**Independent Test**: `.venv/bin/python -m pytest tests/test_lattes_productions.py -q` passes.

### Tests for User Story 2

- [X] T007 [US2] Create `tests/test_lattes_productions.py` (in-memory SQLite fixture with `research_productions`, `production_types`, `production_authors` tables, as in `tests/test_lattes_articles.py`) with failing `_find_production` tests importing it from `src.flows.lattes.projects`: matches across capitals, accents and punctuation; lowest id when several match; different year or different type gives `None`; title that normalizes to empty (blank, `"..."`) gives `None` without a query; no fuzzy, prefix or containment match.
- [X] T008 [US2] In `tests/test_lattes_productions.py`, add failing `ingest_technical_productions_task` cases (stub `carry`/`create_production` as the existing task tests do, or use the real helpers if they work on the in-memory schema), per `contracts/production-matching.md`: two authors with differently typed titles give 1 production and 2 links; same title other year or other type gives 2 productions; one CV listing "Processo exemplo" and "Processo Exemplo." gives 1 production and 1 link; blank title creates a new production each time; rerun for the same author writes nothing the second time. Run the file and confirm the new tests fail.

### Implementation for User Story 2

- [X] T009 [US2] In `src/flows/lattes/projects.py`, add `_find_production(session, title, year, type_id) -> Optional[int]` next to `_find_article`, exactly as in `plan.md` Design notes (column-only SQL ordered by id, title compared in Python with `normalize_text`, empty name returns `None`).
- [X] T010 [US2] In `src/flows/lattes/projects.py`, in `ingest_technical_productions_task`, replace the exact-title `SELECT id FROM research_productions WHERE title = :t ...` query by `_find_production`, keep the `lazy="joined"` / psycopg2 comment and the `production_authors` absence check before the insert, and update the docstring (normalized matching, spec 044). Run `.venv/bin/python -m pytest tests/test_lattes_productions.py tests/test_lattes_articles.py -q`; all green.

**Checkpoint**: US2 complete and testable alone.

---

## Phase 5: User Story 3 - Stable identifiers for merged productions (P2)

**Goal**: rule version 10 forces one rebuild; `research_production_decision` stays unchanged (FR-009, FR-010).

**Independent Test**: `.venv/bin/python -m pytest tests/test_rule_version_guard.py tests/test_save_horizon_id_history.py tests/test_ensure_db.py -q` passes.

### Tests for User Story 3

- [X] T011 [US3] In `tests/test_rule_version_guard.py`: change the two `assert HORIZON_RULE_VERSION == 9` (in the version 8 reset test and `test_a_version_8_database_is_rebuilt_once_and_not_again`) to `== 10`; add `test_a_database_written_before_spec_044_needs_a_reset` (stamp `'9'`, assert `rule_version_requires_reset` is True, comment citing spec 044) and `test_a_database_written_under_version_10_needs_no_reset` (stamp `'10'`, False); change the "rebuilt once" test (or add a version 9 twin) so a version 9 database is reset once and not again (SC-005). Run the file and confirm the new/changed tests fail.
- [X] T012 [US3] Add a test (in `tests/test_rule_version_guard.py` or the existing horizon identity test module found with `git grep -n research_production_decision tests`) asserting two titles equal after `normalize_text` with the same year and type name get the same `research_production_decision` id and natural key, and that a different year or type gives another id (FR-009, US3 scenario 3). It should pass already; no implementation change.

### Implementation for User Story 3

- [X] T013 [US3] In `src/core/logic/horizon_identity.py`, set `HORIZON_RULE_VERSION = 10` and add the comment `# 10 (branch 044): technical and patent productions are matched by the normalized title, year and type, so copies typed with other capitals, accents or punctuation are merged by one rebuild.` after the earlier version comments. Run `.venv/bin/python -m pytest tests/test_rule_version_guard.py tests/test_save_horizon_id_history.py tests/test_ensure_db.py -q`; all green.
- [X] T014 [US3] Merge-time check (do when preparing the merge, not before): run `git fetch origin && git show origin/main:src/core/logic/horizon_identity.py | grep -n HORIZON_RULE_VERSION`. If main has 9 keep 10. If main moved past 9, take the next number and update `horizon_identity.py`, the guard tests and the spec 044 mentions; if main still has 8 nothing changes here. Record the decision in the PR description (as spec 043 T047, research R10). Checked 2026-11-30: origin/main has 9, so 10 stays; final re-check at merge time.

**Checkpoint**: all three stories done; code complete.

---

## Phase 6: Documentation

**Purpose**: spec 043 records the grant change (FR-011, FR-014); backlog records the known gaps.

- [ ] T015 In `specs/043-lattes-new-portal/research.md`, add row **D17** to the intentional-differences table after D16: `informacoes_pessoais.bolsa_produtividade`, old: grant text from the HTML header; now: `Bolsista de {description} do CNPq[ - Nível {category}]` from `estrutura.cvdoc.BOLSA` for PQ/DT/"Produtividade..." grants, else `""`; scale 10 of 435 CVs (2026-11-30); reason and the known limitation that FAPES/FUNDECT grants are not in the CNPq block and stay missing (spec 044). Edit the **D8** row to remove `bolsa_produtividade` from its field list with "see D17", and rewrite **R12** to point to D17 (decision superseded for this field; the other header fields stay `""`; the source is `BOLSA`, not `indicadores/preview`).
- [ ] T016 In `specs/043-lattes-new-portal/data-model.md` (line with `bolsa_produtividade`, `sexo`, ...), remove `bolsa_produtividade` from the `""` list and add a row for it pointing to D17. In `specs/043-lattes-new-portal/contracts/lattes-json.md` (line 39) replace "always `""` for now (D8, R12)" with "filled from `BOLSA` (D17), `""` when no productivity grant".
- [ ] T017 In `specs/043-lattes-new-portal/quickstart.md` (lines 80-81), replace the "`bolsa_produtividade` is empty, so the docentes report's PQ count is 0 (research R12)" known-gap bullet with: filled from `BOLSA` (D17); grants of other agencies (FAPES/CNPq, FUNDECT/CNPq) are still missing.
- [ ] T018 In `docs/backlog.md`, add a section "Follow-ups — origin: `specs/044-lattes-followups` (2026-11-30)" after the last section with **TD-064** (grants of other agencies, FAPES/CNPq and FUNDECT/CNPq, are not in `estrutura.cvdoc.BOLSA` and stay missing from the docentes report; free text is not parsed; Status: Open) and **TD-065** (near-duplicate productions that differ beyond accents, case, punctuation and spacing stay separate, FR-013; Status: Open). Counts only, no names or titles.

---

## Phase 7: Polish and final checks

- [ ] T019 Run CI lint on the changed `.py` files only (list them with `git diff --name-only main -- '*.py'`), using the venv tools: `/home/henriq/Projects/gith/horizon_etl/.venv/bin/black --check <files>` (24.10.0), `/home/henriq/Projects/gith/horizon_etl/.venv/bin/isort --check-only --profile black <files>` (5.13.2; use the profile that `make format-check` uses), and `/home/henriq/Projects/gith/horizon_etl/.venv/bin/flake8 --select=E9,F63,F7,F82 <files>`. Fix and re-run until clean.
- [ ] T020 Run the full test suite: `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest -q`. All green. Fix any regression before finishing.

---

## Dependencies & Execution Order

- Phase 1 first; Phase 2 is empty.
- US1 (T002-T006), US2 (T007-T010), US3 (T011-T014) touch different files and could be reordered, but run in ID order. Within each story: tests, see them fail, implementation.
- T013 (rule version) goes after T010 so the bump ships with the ingestion change. T014 is a merge-time task.
- Docs (T015-T018) after the code is final; T019-T020 last.

## Implementation Strategy

MVP is US1 (T001-T006): grant text, no rebuild. Then US2 and US3 together, because the rule-version bump and the lookup change ship in the same release (one rebuild).

## Manual maintainer steps (not tasks; no rebuild, weekly run or network access here)

- Back up `db/horizon.db` and `data/`, then regenerate `data/lattes_json/` from the cache (download phase convert step) and run `make report-docentes-exec`: the box should list 1 docente (quickstart section 2). The regenerated report is not committed unless asked.
- Run `make weekly-flows` twice: the first rebuilds once (rule version 9 to 10), the second must not (SC-005). Check the quickstart section 4 counts (0 groups by normalized title + year + type, about 4,356 productions, 0 suffixed production ids, `rebuild` aliases for the old suffixed ids, `rule_version` 10).
- Offline baseline counts before the run (quickstart section 3).
