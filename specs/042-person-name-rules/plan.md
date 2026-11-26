# Implementation Plan: Person name rules (non-names stored as people)

**Branch**: `042-person-name-rules` | **Date**: 2026-11-26 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/042-person-name-rules/spec.md`

## Summary

Texts that are not names are stored as persons through two Lattes entry
points: the advisor and co-advisor of an academic degree, and the members of
a Lattes project. Three rule gaps in `src/core/logic/person_name_rules.py`
are closed, and the existing rows are removed by one rebuild.

1. **G1, ordinal after a title.** `_ADVISOR_TITLE` gets a shared ordinal
   suffix for `dr`, `prof` and `professor` ("Dr.ª", "Prof.º", "Drº",
   "Dr.a" with a lower-case "a"), and `_drop_titles` strips a leading
   "ª"/"º". "Dr.ª Andréa Pontes Viana" gives "Andréa Pontes Viana" and
   matches the existing person (research R2).
2. **G2, "no advisor" statements.** A new `is_no_advisor(name)`: an accented
   "Não " start; an unaccented "Nao " start followed by a lower-case word or
   in an all-upper value; or an exact value of `_NO_ADVISOR` (`sem
   orientador`, `nenhum`, `inexistente`, `n/a`, `-` and the 041 values).
   `advisor_name` returns `None` for them (R3).
3. **G3, role labels.** A new `is_role_label(text)` with `ROLE_LABELS`,
   whole-value match after stripping spaces, dashes and dots, ignoring case
   and accents. The Lattes project strategy skips such members, and
   `advisor_name` rejects them (R4).
4. **Cleanup.** `HORIZON_RULE_VERSION` goes from 7 to 8. The weekly guard
   rebuilds a version 7 database once; no separate cleanup step (R1).
5. **Out of scope.** G4 (swapped title/advisor fields, person 8932) and
   "Curso sem orientador" go to `docs/backlog.md` as TD-062 and TD-063 (R8).
   `START_TITLE` and the student rule stay unchanged (R5).

Measured on the 2026-11-23 archive: 15 persons go (the 11 of the spec plus
8390 "Não houve", 11512 "Sem orientador", and the ordinal duplicates 8476
and 9622), researchers 18,214 -> 18,199 (R6).

## Technical Context

**Language/Version**: Python 3.12 in GitHub Actions; the local `.venv` runs 3.14

**Primary Dependencies**:
- standard library only (`re`, `unicodedata`); scoped inline flags
  `(?-i:…)` need Python 3.7 or later;
- Prefect (the Lattes flows, unchanged in structure);
- no new dependency.

**Storage**: SQLite `db/horizon.db`.
- Rows affected by the rebuild: `persons`, `academic_educations`
  (`advisor_id`, `co_advisor_id`), `team_members`, the identity index.
- `horizon_meta.rule_version` 7 -> 8.
- No schema change.

**Testing**: pytest (install into `.venv` if missing; quickstart step 0).
- `tests/test_person_name_rules.py`: every row of contract sections 1-3,
  including `co=True` for the Andréa case and both role fragments.
- `tests/test_lattes_projects_strategy.py`: role-label members are skipped,
  "João Integrante" is kept (contract 4).
- `tests/test_rule_version_guard.py`: `== 7` becomes `>= 7`; a version 7
  database needs a reset; a version 8 database needs none.
- `tests/test_student_name_rules.py`: run unchanged (no regression, R5).
- Then the full suite, and black, isort and flake8 on the touched files.

**Target Platform**: Linux, local runs and the GitHub Actions weekly workflow

**Project Type**: ETL pipeline (Prefect flows + domain logic)

**Performance Goals**: none new; two short regex checks per degree advisor
and one set lookup per project member

**Constraints**:
- No new setting, Makefile target or workflow input; no schema change; the
  export shape is unchanged.
- The id rules are unchanged; only the rule version goes up.
- No rule rejects an advisor for its length or connectors (FR-008).
- Never use `uv run` in this checkout; use `.venv/bin/python`.

**Scale/Scope**: 431 curricula; 1,943 Lattes degrees (21 advisor values
change), 3,990 Lattes initiatives (13 member entries skipped). Three source
files, three test files, the backlog.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Status | Notes |
|-----------|--------|-------|
| I. Ports & Adapters | PASS | The rules stay in the pure module `src/core/logic/person_name_rules.py`; the strategy (core) and the Lattes flow call it. No adapter import, no new port. |
| II. Domain-First Data Modeling | PASS | `Person` and the degree and team entities are used as they are; no field is added. |
| III. Prefect Flow Orchestration | PASS | No new flow or script; the rebuild runs inside the existing weekly flow guard. |
| IV. Audit-Driven Data Quality | PASS | The quickstart counts the 15 persons and 21 links before and after, diffs all person names (SC-003) and checks that every old horizon_id resolves. |
| V. LGPD Compliance | PASS | Only names already stored and public are handled; no CPF, phone or e-mail is read or printed. |
| Data Integrity: 2. Idempotency | PASS | The rules depend on the text alone. A second run under version 8 writes nothing (FR-010). |
| Data Integrity: 3. Re-creatable | PASS | The rule version goes from 7 to 8 and the database is rebuilt before use; incremental runs and rebuilds use the same rules. |
| Data Integrity: 4. Published identity history | PASS | The id rules are unchanged. Removed persons are reported as retired, the three duplicates as aliases or retired (R7). |
| Data Integrity: 7. Sources of truth | PASS | Raw curricula are not changed; G4 is a source error and stays (TD-062). |
| Development Workflow | PASS | Tests are written before the change; full suite, formatters and linter on touched files. |

Re-check after Phase 1: PASS, no violation to justify.

## Project Structure

### Documentation (this feature)

```text
specs/042-person-name-rules/
├── plan.md              # This file
├── research.md          # Phase 0: decisions R1-R9
├── data-model.md        # Phase 1: rule objects and rows touched
├── quickstart.md        # Phase 1: how to validate
├── contracts/
│   └── person-name-rules.md   # Phase 1: contract tables
├── checklists/
│   └── requirements.md  # From /speckit-specify
└── tasks.md             # Phase 2 (/speckit-tasks, not created here)
```

### Source Code (repository root)

```text
src/core/logic/
├── person_name_rules.py      # _ORDINAL in _ADVISOR_TITLE (dr, prof, professor);
│                             # _drop_titles strips leading ª/º;
│                             # _NOT_DEFINED -> _NO_ADVISOR (+ sem orientador, inexistente, n/a, -);
│                             # NEW is_no_advisor(name), ROLE_LABELS, is_role_label(text);
│                             # advisor_name returns None for role labels and no-advisor values;
│                             # docstring: branch 042 and the new contract.
│                             # START_TITLE, is_name_fragment, _FRAGMENT_WORDS unchanged (R5)
├── strategies/
│   └── lattes_projects.py    # line 59: skip when is_name_fragment(m_name) or is_role_label(m_name);
│                             # import is_role_label; comment "Branch 042"
└── horizon_identity.py       # HORIZON_RULE_VERSION 7 -> 8, comment line for branch 042

src/flows/lattes/
└── projects.py               # lines 686 and 696: NO code change; advisor_name returns None
                              # and no person is resolved or created (optional comment touch only)

tests/
├── test_person_name_rules.py         # contract sections 1-3
├── test_lattes_projects_strategy.py  # contract section 4
└── test_rule_version_guard.py        # contract section 5

docs/backlog.md               # TD-062 (G4, person 8932), TD-063 ("Curso sem orientador", 11985);
                              # TD-048 status line for branch 042
```

**Structure Decision**: the existing single-project layout. All rules stay in
`person_name_rules.py`; the only call-site edit is the member filter of the
Lattes project strategy. The degree flow needs no change because
`advisor_name` already gates person creation.

## Answers to the questions left to planning

- **Does `START_TITLE` (student rule) need the G1 change?** No (R5). No
  student in the 2026-11-23 data holds "ª" or "º" (0 of 11,634 students,
  0 of 11,142 Lattes advisorship records). `START_TITLE` also feeds
  `is_initial` and `_SECOND_PERSON`, which already handle "Dr.ª" correctly,
  so changing it would only widen three consumers for no gain.
- **Expected counts after the rebuild** (same sources, R6): persons
  18,214 -> 18,199 (-15); null researchers 753 -> 740; outside IFES
  3,246 -> 3,244; students and researchers-only unchanged; 21 degree links
  fixed (18 emptied, 3 moved to the real person); 13 member entries (5 team
  links) skipped; 12 ids retired and 3 aliases or retired.

## Complexity Tracking

No violation to justify.
