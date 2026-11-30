# Quickstart: validate spec 042

**Feature**: `042-person-name-rules`

The batch rule applies: local validations, then weekly runs on the fork. No
weekly, `full-refresh` or `db-reset` starts without the maintainer's
go-ahead. Back up `db/horizon.db` and `data/` before any local run that
writes. Do not use `uv run` in this checkout; call `.venv/bin/python`
directly.

## 0. Test tools

The local venv may lack the test tools. When `.venv/bin/python -m pytest
--version` fails:

```bash
.venv/bin/python -m pip install pytest black isort flake8
```

## 1. Unit tests

```bash
.venv/bin/python -m pytest tests/test_person_name_rules.py tests/test_student_name_rules.py tests/test_lattes_projects_strategy.py tests/test_rule_version_guard.py -q
```

Then the full suite (`.venv/bin/python -m pytest -q`), and black, isort and
flake8 on the touched files.

## 2. Baseline (before), on the 2026-11-23 archive

Read-only script in the session scratchpad over
`data/exports/exports_canonical.zip`:

| Check | Expected before |
|---|---|
| Persons in `researchers_canonical.json` | 18,214 |
| Persons whose name starts with "ª"/"º", is a "não" statement (contract 2) or a bare role label (contract 3) | 15 (ids in research R6) |
| `academic_education` entries whose advisor or co-advisor is one of them | 21 |
| Initiative team links to 11529 / 11531 | 5 |
| Prototype rules diffed with current rules on every `source_records` payload | 21 advisor values and 13 member entries change, nothing else |

## 3. Local validation 1 (rebuild)

The local database is at rule version 7, so the guard resets it. After the
go-ahead, run the weekly locally, then:

- `horizon_meta.rule_version` is `8`.
- The 15 persons are absent (0 for the check of section 2), and no other
  person name changed: diff the sorted names of `researchers_canonical.json`
  before and after; the only differences are the 15 names (SC-003).
- Counts: researchers 18,199, null researchers 740, outside IFES 3,244, with
  the same sources (research R6). Other counts move only with new sources.
- Spot checks:
  - the degree of Carlos Antonio Beserra da Silva Júnior with co-advisor
    "Dr.ª Andréa Pontes Viana" points to person "Andréa Pontes Viana" (the
    former 11924);
  - the degrees with "Prof.º Drº Cherlio Scandian" and "Prof. Dr.º Hélio
    Rosetti Júnior" point to the clean persons;
  - the degrees of Zamith França Neto have no advisor;
  - the projects of Victor Hugo da Silva Valério list no "- Integrante" or
    "- Coordenador".
- Every horizon_id of the previous archive resolves: directly, through an
  alias, or as `retired`. Record whether `person:h:4f3cd21c2729`
  (ª Andréa), `person:h:3bd81d4bfa73` (º Hélio) and `person:h:3736573473a2`
  (º Drº Cherlio) became aliases or retired (research R7).
- Person 8932 (G4) and 11985 ("Curso sem orientador") are still present
  (TD-062, TD-063).

## 4. Local validation 2 (fixpoint)

Run again with the same sources: no reset, no data change against
validation 1; only `ingestion_runs` grows.

## 5. Fork runs

1. Push the branch to the fork (origin) only.
2. Dispatch the weekly on `042-person-name-rules` after the go-ahead.
3. Check the archives of that run against section 3. The first run after a
   rebuild may miss items of curricula whose download failed and shows the
   matcher drift of TD-061; compare the second run.
