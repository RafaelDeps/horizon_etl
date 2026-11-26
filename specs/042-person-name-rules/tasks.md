---

description: "Task list for spec 042 person-name-rules"
---

# Tasks: Person name rules (non-names stored as people)

**Input**: Design documents from `/specs/042-person-name-rules/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/person-name-rules.md, quickstart.md

**Tests**: Requested by the plan (tests written before the change). Test tasks come first in each story and must FAIL before the implementation task that follows.

**Execution**: All tasks are strictly sequential (run in ID order, no parallel markers). Never use `uv run`; call `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python` directly. Do not start any weekly, full-refresh or db-reset run (the rebuild happens only in the weekly flow, after the maintainer's go-ahead).

## Format: `[ID] [Story] Description`

## Phase 1: Setup

**Purpose**: Test tooling and a green baseline

- [X] T001 Check `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest --version`; if it fails, run `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pip install pytest black isort flake8` (quickstart step 0)
- [X] T002 Run the baseline `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest tests/test_person_name_rules.py tests/test_student_name_rules.py tests/test_lattes_projects_strategy.py tests/test_rule_version_guard.py -q` and record that it is green before any change

---

## Phase 2: Foundational

**Purpose**: Shared rule objects that US1 to US3 build on

- [X] T003 Read `/home/henriq/Projects/gith/horizon_etl/src/core/logic/person_name_rules.py` (`_ADVISOR_TITLE`, `_drop_titles`, `_NOT_DEFINED`, `advisor_name`, `START_TITLE`, module docstring) and `/home/henriq/Projects/gith/horizon_etl/specs/042-person-name-rules/research.md` R2-R5 to confirm the exact edit points; change no file
- [X] T004 Add the module docstring note for branch 042 (new contract: ordinals after titles, `is_no_advisor`, `is_role_label`) in `/home/henriq/Projects/gith/horizon_etl/src/core/logic/person_name_rules.py`

**Checkpoint**: Edit points known; `START_TITLE`, `is_name_fragment` and `_FRAGMENT_WORDS` stay untouched (R5)

---

## Phase 3: User Story 1 - Honorific ordinals never part of an advisor name (Priority: P1) MVP

**Goal**: "Dr.ª", "Prof.º", "Drº", "Dr.a" are removed completely; the advisor resolves to the existing person.

**Independent Test**: contract section 1 table passes, including `co=True` for the Andréa case.

- [X] T005 [US1] Add a test for every row of contract section 1 (both `co=False` and `co=True` columns, including "Drumond", "Profeta", "Draghi" kept intact) to `/home/henriq/Projects/gith/horizon_etl/tests/test_person_name_rules.py`; run `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest tests/test_person_name_rules.py -q` and confirm the new ordinal rows FAIL
- [X] T006 [US1] In `/home/henriq/Projects/gith/horizon_etl/src/core/logic/person_name_rules.py` add a shared `_ORDINAL` suffix (ª, º, lower-case "a" after a full stop) to `_ADVISOR_TITLE` for `dr`, `prof` and `professor`, and make `_drop_titles` strip a leading "ª"/"º"; leave `START_TITLE` unchanged
- [X] T007 [US1] Run `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest tests/test_person_name_rules.py tests/test_student_name_rules.py -q`; section 1 rows and the 041 and student rows must all pass

**Checkpoint**: US1 works and the student rule has not regressed

---

## Phase 4: User Story 2 - "No advisor" statements are not people (Priority: P1)

**Goal**: `advisor_name` returns `None` for "no advisor" values.

**Independent Test**: contract section 2 tables pass.

- [X] T008 [US2] Add tests for every row of both contract section 2 tables (`advisor_name` rows and `is_no_advisor` input rows, including "Nao Nguyen", "Naomi Souza", "Curso sem orientador", "Ana Não" kept or False) to `/home/henriq/Projects/gith/horizon_etl/tests/test_person_name_rules.py`; run them and confirm they FAIL (import of `is_no_advisor` fails)
- [X] T009 [US2] In `/home/henriq/Projects/gith/horizon_etl/src/core/logic/person_name_rules.py` rename `_NOT_DEFINED` to `_NO_ADVISOR` (add `sem orientador`, `nenhum`, `inexistente`, `n/a`, `-`, keep the 041 values) and add `is_no_advisor(name)`: accented "Não " start (any case); unaccented "Nao " start followed by a lower-case word or an all-upper value; or exact `_NO_ADVISOR` value, ignoring case and accents
- [X] T010 [US2] Make `advisor_name` in `/home/henriq/Projects/gith/horizon_etl/src/core/logic/person_name_rules.py` return `None` when `is_no_advisor` is true for the extracted value; update remaining references to `_NOT_DEFINED` (Grep `src/` and `tests/`)
- [X] T011 [US2] Run `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest tests/test_person_name_rules.py tests/test_student_name_rules.py -q` and confirm all pass

**Checkpoint**: US1 and US2 work; the degree flow in `/home/henriq/Projects/gith/horizon_etl/src/flows/lattes/projects.py` (lines 686, 696) needs no change

---

## Phase 5: User Story 3 - Role labels are not people (Priority: P2)

**Goal**: Role-label members are skipped; role labels are rejected as advisors.

**Independent Test**: contract sections 3 and 4 pass; "João Integrante" is kept.

- [X] T012 [US3] Add tests for every row of contract section 3 (the `is_role_label` table, the `NAMES` rows as False, and the two `advisor_name` rows) to `/home/henriq/Projects/gith/horizon_etl/tests/test_person_name_rules.py`; run them and confirm they FAIL
- [X] T013 [US3] Add `ROLE_LABELS` and `is_role_label(text)` to `/home/henriq/Projects/gith/horizon_etl/src/core/logic/person_name_rules.py`: whole-value match after collapsing spaces and stripping `" -–."` at both ends, ignoring case and accents; `None` and `""` give False
- [X] T014 [US3] Make `advisor_name` in `/home/henriq/Projects/gith/horizon_etl/src/core/logic/person_name_rules.py` return `None` for role labels; run `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest tests/test_person_name_rules.py -q` and confirm green
- [X] T015 [US3] Add tests for every row of contract section 4 to `/home/henriq/Projects/gith/horizon_etl/tests/test_lattes_projects_strategy.py` (follow its existing `map_row` helper style; "- Integrante", "- Coordenador", "Bolsista" skipped, "João Integrante" kept, "D" skipped); confirm the skip rows FAIL
- [X] T016 [US3] In `/home/henriq/Projects/gith/horizon_etl/src/core/logic/strategies/lattes_projects.py` (about line 59) import `is_role_label` and skip a member when `is_name_fragment(m_name) or is_role_label(m_name)`; add the comment "Branch 042"
- [X] T017 [US3] Run `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest tests/test_lattes_projects_strategy.py tests/test_person_name_rules.py -q` and confirm green

**Checkpoint**: US1 to US3 work

---

## Phase 6: User Story 4 - Existing junk persons cleaned up (Priority: P2)

**Goal**: A version 7 database is rebuilt once; a version 8 database is not.

**Independent Test**: contract section 5.

- [X] T018 [US4] Update `/home/henriq/Projects/gith/horizon_etl/tests/test_rule_version_guard.py`: change `assert HORIZON_RULE_VERSION == 7` to `>= 7` in the version 6 test; flip the version 7 test so a version 7 database needs a reset (`is True`); add a version 8 test (`UPDATE ... '8'`) asserting no reset (`is False`); run it and confirm the version 7 and 8 assertions FAIL
- [X] T019 [US4] In `/home/henriq/Projects/gith/horizon_etl/src/core/logic/horizon_identity.py` raise `HORIZON_RULE_VERSION` from 7 to 8 and add a comment line for branch 042 (follow the 036 and 041 comment lines)
- [X] T020 [US4] Run `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest tests/test_rule_version_guard.py -q`; Grep `/home/henriq/Projects/gith/horizon_etl/tests` and `/home/henriq/Projects/gith/horizon_etl/src` for other hard-coded `rule_version` 7 expectations and fix any that fail

**Checkpoint**: The bump is in; the rebuild itself runs only in the weekly flow (quickstart sections 3 to 5, needing the maintainer's go-ahead, not part of these tasks)

---

## Phase 7: User Story 5 - Swapped fields out of scope (Priority: P3)

**Goal**: G4 and "Curso sem orientador" are logged, not handled by a rule.

**Independent Test**: `docs/backlog.md` has the items; no rule rejects an advisor by length or connectors.

- [X] T021 [US5] Append TD-062 (swapped title and advisor fields, person 8932, CV `206_José-Claudio-Valbuza_*`; no rule because both heuristics can reject real names; Status: Open) to `/home/henriq/Projects/gith/horizon_etl/docs/backlog.md` after TD-061, in the same bullet style
- [X] T022 [US5] Append TD-063 ("Curso sem orientador", person 11985, not an exact no-advisor value so it is kept; Status: Open) to `/home/henriq/Projects/gith/horizon_etl/docs/backlog.md` after TD-062
- [X] T023 [US5] Edit the TD-048 status line in `/home/henriq/Projects/gith/horizon_etl/docs/backlog.md` to add: branch 042 closes the ordinal titles, "no advisor" statements and role-label members (rule version 8); validation pending; remaining cases in TD-062 and TD-063

---

## Phase 8: Polish & Final Validation

- [X] T024 Run `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m black` and `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m isort` on the touched files: `src/core/logic/person_name_rules.py`, `src/core/logic/strategies/lattes_projects.py`, `src/core/logic/horizon_identity.py`, `tests/test_person_name_rules.py`, `tests/test_lattes_projects_strategy.py`, `tests/test_rule_version_guard.py` (absolute paths under `/home/henriq/Projects/gith/horizon_etl/`)
- [X] T025 Run `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m flake8` on the same files and fix any finding
- [X] T026 Run `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest tests/test_person_name_rules.py tests/test_student_name_rules.py tests/test_lattes_projects_strategy.py tests/test_rule_version_guard.py -q` (quickstart step 1) and confirm green
- [X] T027 Run the full suite `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python -m pytest -q` and confirm green

---

## Dependencies & Execution Order

- Phase 1 then Phase 2, then US1 (T005-T007), US2 (T008-T011), US3 (T012-T017), US4 (T018-T020), US5 (T021-T023), then Polish (T024-T027).
- US1, US2 and US3 edit the same file (`person_name_rules.py`), so they run in order; US2 and US3 both change `advisor_name`.
- Within a story: tests first and failing, then implementation, then a green run.
- US4 is independent of the rules but is placed after them so the final suite runs against the finished state.
- Quickstart sections 2 to 5 (archive baseline, local rebuild, fixpoint, fork runs) are maintainer-gated and not tasks here.

## Implementation Strategy

MVP is US1 (T001-T007). Then add US2, US3, US4 and US5 in order, running the story's tests after each, and finish with T024-T027.
