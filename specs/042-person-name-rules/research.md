# Research: Person name rules (non-names stored as people)

**Feature**: `042-person-name-rules` | **Date**: 2026-11-26

All measurements are read-only, on the published archive of the weekly run of
2026-11-23 (`data/exports/exports_canonical.zip`, commit `2e4d162`): 18,214
persons in `researchers_canonical.json`, 1,943 Lattes academic educations and
3,990 Lattes initiatives in `source_records_canonical.json` (whose
`raw_payload_json` holds the degree description and the raw project members
exactly as the flow reads them). The raw curricula (`data/lattes_json/`) are
not in this checkout; the source records are the same texts. A prototype of
the new rules ran in the session scratchpad against every one of these
payloads and was diffed with the current rules. Only counts and public names
are quoted; no CPF or phone number was read.

## R1. Why the fix needs the rule version (7 -> 8)

- **Finding**: a curriculum is skipped when its content hash and the rule
  version equal the recorded ones (`Document.unchanged`,
  `src/core/logic/document_skip.py`). A rule change alone would reach only
  curricula whose content changed, so the 15 persons of R6 would stay, and
  the incremental database would differ from a rebuild (constitution, Data
  Integrity rule 3).
- **Decision**: `HORIZON_RULE_VERSION` goes from 7 to 8 in
  `src/core/logic/horizon_identity.py`, with a comment line for branch 042.
  The weekly guard (`_reset_if_rule_version_changed`,
  `src/flows/pipelines/weekly_orchestrator.py:377`) rebuilds a database
  written under version 7 once. No separate cleanup step (clarification of
  2026-11-26, option C). The id rules (which fields form each key) do not
  change.
- **Rationale**: the same mechanism as branch 036 (5 -> 6) and branch 041
  (6 -> 7). A one-off delete would have to unlink `academic_educations`,
  `team_members` and the identity index by hand, and could not merge the
  three duplicates into their real persons the way the matcher does on a
  rebuild.
- **Alternatives considered**: a cleanup migration (more code, a second path
  that a rebuild never runs, so the two could drift); an export-only filter
  (the persons and their links stay in the database).

## R2. G1: the ordinal after the full stop of a title

- **Finding**: `_ADVISOR_TITLE` accepts `dr[aª]?` and `prof[aª]?`, so the
  ordinal is expected right after the letters ("Drª"). In "Dr.ª", "Prof.º",
  "Dr.º" and "Dr.a" the ordinal follows the full stop; the rule removes only
  "Dr." and leaves "ª …" or "º …". The loop of `_drop_titles` then stops,
  because "ª" is no title and `lstrip(" .,:-–")` keeps it.
- **Finding**: on the 1,943 degree descriptions, three texts are affected,
  one more than the handoff listed:
  - `Coorientador: Dr.ª Andréa Pontes Viana.` gives `ª Andréa Pontes Viana`
    (person 11941, duplicate of 11924);
  - `Orientador: Prof. Dr.º Hélio Rosetti Júnior` gives `º Hélio Rosetti
    Júnior` (person 8476, duplicate of 3429);
  - `Orientador: Prof.º Drº Cherlio Scandian.` gives `º Drº Cherlio Scandian`
    (person 9622, duplicate of 8651). Here "Drº" (ordinal "º" with no full
    stop) is not covered either.
- **Decision**: two changes in `src/core/logic/person_name_rules.py`.
  1. A shared ordinal suffix for `dr`, `prof` and `professor` in
     `_ADVISOR_TITLE`:
     `_ORDINAL = r"(?:[aª]|\.?\s?[ªº]|\.(?-i:a)(?=[.\s:]|$))?"`.
     It accepts "Dra"/"Drª" (as today), "Drº", "Dr.ª", "Dr. ª", "Dr.º",
     "Prof.ª", and "Dr.a"/"Prof.a" only with a lower-case "a" followed by a
     full stop, a space, a colon or the end.
  2. `_drop_titles` also strips "ª" and "º" at the start
     (`lstrip(" .,:-–ªº")`). No name starts with an ordinal sign, so this
     covers "Dr.ªAndréa" (no space) and any title form not listed.
- **Rationale**: the lower-case-only "a" keeps an initial: "Dr.A. Souza" or
  "Dr.Ana Souza" must not lose a letter. With the rule, "Dr.Ana Souza" gives
  "Ana Souza" (the "Dr" is removed by the existing alternative and the full
  stop by the loop) and "Dr. A. Souza" gives "A. Souza", as today. The
  ordinal signs "ª"/"º" cannot belong to a name, so they need no guard.
  Surnames such as "Drumond", "Profeta" and "Draghi" are untouched, because
  every title alternative is still followed by the lookahead
  `(?=[.\s:]|$)`.
- **Verification**: the prototype gives the same result as today on every
  row of the 041 contract table (`tests/test_person_name_rules.py`, 26
  descriptions), and the only differences on the 1,943 descriptions are the
  three texts above plus the G2 texts of R3.
- **Alternatives considered**: `dr(?:\.?[aª])?\.?` from the handoff (with
  IGNORECASE it also takes the capital "A" of an initial, "Dr.A. Souza" ->
  "Souza"); only the `lstrip` change (does not cover "Dr.a", whose "a" is a
  letter that may start a name).

## R3. G2: "no advisor" statements

- **Finding**: `_NOT_DEFINED` holds `nao definido`, `nao definida`, `nao ha`
  and `nenhum`, compared to the whole value. On the 1,943 descriptions, 18
  advisor values are statements, all of them stored as persons today:

  | Value | Fields | Person |
  |---|---|---|
  | Não se aplica | 4 | 11504 |
  | Não houve | 3 | 8390 (not in the handoff) |
  | não consta | 2 | 9815 |
  | Sem orientador | 2 | 11512 (not in the handoff) |
  | Não Houve Orientador / Não houve orientador | 2 | 11744 (same key) |
  | Não aplica | 1 | 8710 |
  | Não exigido | 1 | 10613 |
  | Não se Aplicou | 1 | 10991 |
  | NÃO EXISTE | 1 | 11480 |
  | Nao houve necessidade de monografia | 1 | 11746 |

- **Decision**: a new public `is_no_advisor(name) -> bool`, applied by
  `advisor_name` to the extracted value (after titles, second person and work
  title are cut), as the clarification of 2026-11-26 states:
  - the value, in NFC form, matches `^n[ãÃ]o\s` ignoring case (accented
    "Não", any case, then a space);
  - or it matches `^nao\s+(\S)` ignoring case and the captured first letter
    of the next word is lower case, or the whole value is upper case
    (`value.isupper()`);
  - or its plain form (`_plain`, edge dots and spaces stripped) is in
    `_NO_ADVISOR = {"nao definido", "nao definida", "nao ha", "nenhum",
    "sem orientador", "inexistente", "n/a", "-"}`. `_NOT_DEFINED` is renamed
    to `_NO_ADVISOR`; the four old values stay.
- **Rationale**: "Nao" is a real given name ("Nao Nguyen"), so the
  unaccented form needs the lower-case or all-upper evidence. No person of
  the 2026-11-23 export starts with "Não " or with "Nao " other than the
  junk ones (checked on the 18,214 persons). The NFC step matters because a
  decomposed "ã" (a + combining tilde) would not match `[ãÃ]`.
- **Limit**: "Curso sem orientador" (person 11985) is a statement but not an
  exact `sem orientador`; the spec asks for an exact match, so it stays and
  is logged in `docs/backlog.md` (TD-063, R8). An all-upper "NAO NGUYEN"
  would be rejected; accepted by the clarification (no case in the data).
- **Alternatives considered**: any plain value that starts with `nao `
  (rejects "Nao Nguyen"); a substring match on "orientador" (rejects
  "Rodrigo Fernandes Calhau Orientador", a real advisor with a trailing
  label).

## R4. G3 and FR-005: one role-label check for members and advisors

- **Finding**: `is_name_fragment` strips the leading dash, but `coordenador`
  and `integrante` are not in `_FRAGMENT_WORDS`. On the 3,990 Lattes
  initiatives, 13 raw member entries are role labels, all in the curriculum
  of Victor Hugo da Silva Valério: 11 `- Integrante` and 2 `- Coordenador`
  (papel `Integrante`). They are persons 11531 and 11529, with 5 team links
  in `initiatives_canonical.json`.
- **Decision**: a new public `is_role_label(text) -> bool` and a frozen set
  `ROLE_LABELS` (`coordenador`, `coordenadora`, `integrante`, `bolsista`,
  `estudante`, `colaborador`, `colaboradora`, `pesquisador`, `pesquisadora`)
  in `person_name_rules.py`. The value is whitespace-collapsed, passed
  through `_plain`, stripped of `" -–."` at both ends and compared to the
  set. `None` and empty give False (they are fragments already).
  - `src/core/logic/strategies/lattes_projects.py:59` skips a member when
    `is_name_fragment(m_name) or is_role_label(m_name)`.
  - `advisor_name` returns None when `is_role_label(name)`.
- **Rationale**: a separate function, not new words in `_FRAGMENT_WORDS`,
  because `is_name_fragment` is also used by the student rule
  (`student_name_rules._split`) and by its own contract table; mixing role
  labels into it would widen the student rule without a spec. One function
  serves both call sites the spec names (FR-004, FR-005). The whole-value
  match keeps "João Integrante" and "Coordenador do projeto" (the latter is
  no person either, but it is not a bare label and the spec limits the rule).
- **Alternatives considered**: adding the words to `_FRAGMENT_WORDS` (handoff
  option; changes the student rule and the fragment contract); filtering on
  the `papel` field (the junk entries carry a real role, `Integrante`).

## R5. Does START_TITLE (student rule) need the G1 change? No.

- **Finding**: `START_TITLE` is used by `student_name_rules._TITLES_AT_START`,
  by `_TITLE_TOKEN` (`is_initial`) and by `_SECOND_PERSON`. It has the same
  `dr[aª]?` / `prof[aª]?` form, so "Dr.ª Maria Souza" as a student would give
  "ª Maria Souza".
- **Finding**: no student shows it. In the 2026-11-23 export, 0 of 11,634
  persons in `students_canonical.json` and 0 of the `student_names` of the
  11,142 Lattes advisorship source records hold "ª" or "º" at all, and none
  starts with "Não"/"Nao". `is_initial` already treats "Dr.ª" as an initial
  (the token holds a full stop), and `_SECOND_PERSON` matches "Dr" before the
  full stop, so neither is affected.
- **Decision**: `START_TITLE` and `student_name_rules.py` are not changed.
  The G1 change lives only in `_ADVISOR_TITLE` and `_drop_titles`. A
  regression test asserts that `clean_student_name` gives the same result for
  the existing 036/041 contract rows (the test file is run unchanged).
- **Rationale**: the spec scopes the student rule to "only if it shares the
  pattern and must not regress". The patterns are separate constants, there
  is no case in the data, and changing `START_TITLE` would also change
  `is_initial` and `_SECOND_PERSON` (and so the advisor cut too) for no
  measured gain. If a case appears, it belongs to TD-057's family of student
  texts.
- **Alternatives considered**: putting `_ORDINAL` into `START_TITLE` (three
  consumers change behaviour, more contract rows to re-prove).

## R6. Expected counts after the rebuild

Measured by diffing the current and the prototype rules on every payload of
the 2026-11-23 archive. With the same sources, the rebuild under version 8
changes exactly:

| Item | Before (2026-11-23) | After | Change |
|---|---|---|---|
| Persons, `researchers_canonical.json` | 18,214 | 18,199 | -15 |
| of which `null_researchers_canonical.json` | 753 | 740 | -13 |
| of which `outside_ifes_canonical.json` | 3,246 | 3,244 | -2 |
| `students_canonical.json`, `researchers_only_canonical.json` | 11,634 / 2,581 | same | 0 |
| Degree advisor/co-advisor links to a non-name | 21 | 0 | 18 removed, 3 moved to the real person |
| Raw project members that are role labels | 13 entries (5 team links) | 0 | skipped |
| Persons whose name starts with "ª"/"º", a "não" statement or is a bare role label | 15 | 0 | SC-001 |

The 15 persons:
- G1, merged into the real person (3): 11941 -> 11924 Andréa Pontes Viana,
  8476 -> 3429 Hélio Rosetti Júnior, 9622 -> 8651 Cherlio Scandian.
- G2, removed (10): 8390 Não houve, 8710 Não aplica, 9815 não consta, 10613
  Não exigido, 10991 Não se Aplicou, 11480 NÃO EXISTE, 11504 Não se aplica,
  11512 Sem orientador, 11744 Não Houve Orientador, 11746 Nao houve
  necessidade de monografia.
- G3, removed (2): 11529 - Coordenador, 11531 - Integrante.

The spec listed 11 cases (G1-G3); the measurement adds 4 (8476, 9622, 8390,
11512) that the same rules reach, so SC-001 counts 15 -> 0. Person 8932 (G4)
and 11985 ("Curso sem orientador") stay.

Caveats: the first run after a rebuild can miss items of curricula whose
download failed and shows the person-matcher drift of TD-061; compare the
second run, as for branch 041. Other counts move only with new sources.

## R7. Effect on ids

- **Finding**: each of the 15 persons has a `person:h:…` id keyed by its
  name (`rule: name`, e.g. `nao houve` -> `person:h:5d22f4cd3fce`,
  `ª andrea pontes viana` -> `person:h:4f3cd21c2729`).
- **Decision**: nothing new. After the rebuild the history (spec 027)
  reports the 12 removed ids as `retired`; the 3 G1 ids are relinked as
  aliases of the real person when the "key corrected" rule
  (`FUZZY_MATCH_THRESHOLD` 90) pairs them, otherwise they are retired.
  "ª andrea pontes viana" against "andrea pontes viana" is well above 90;
  "º drº cherlio scandian" against "cherlio scandian" may fall below, and
  then the id is retired. Both outcomes satisfy Story 4, scenario 2 ("alias
  or retired"); the quickstart records which one happened.

## R8. G4 and residuals go to the backlog

- **Decision**: two new items in `docs/backlog.md` (the last one is TD-061):
  - **TD-062**: swapped title and advisor fields (person 8932 "A importância
    do RH nas organizações", curriculum of José Claudio Valbuza). Both
    proposed heuristics (repeats the title; more than about 6 words with
    connectors) can reject real names; one known case. Status: Open.
  - **TD-063**: free-text advisor statements outside the exact list, e.g.
    "Curso sem orientador" (person 11985). Status: Open.
- TD-048 gets a line: branch 042 adds ordinals after the full stop, "não"
  statements and role labels.

## R9. Tests and tooling

- **Finding**: the local `.venv` has no pytest at the moment
  (`.venv/bin/python -m pytest` fails with "No module named pytest"); `uv run`
  must not be used here. The quickstart installs the test tools into the
  venv with `.venv/bin/python -m pip install pytest black isort flake8` when
  they are missing.
- **Decision**: tests before code (constitution, Development Workflow):
  `tests/test_person_name_rules.py` gets the rows of the contract;
  `tests/test_lattes_projects_strategy.py` gets the two role members;
  `tests/test_rule_version_guard.py` turns `== 7` into `>= 7`, adds "a
  version 7 database needs a reset" and "a version 8 database needs none".
