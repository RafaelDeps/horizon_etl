# Research: Lattes follow-ups (spec 044)

Planning run of 2026-11-30, unattended. Every decision records its rationale
and the alternatives that were rejected. Measurements are counts only; no
real name, title or value is quoted.

Sources:

- the 435 bundles of 2026-11-30 in `cache/lattes_api/` (read offline,
  converted with the current `convert_bundle` and parsed with
  `LattesParser.parse_technical_productions`);
- `data/exports/exports_canonical.zip` as checked out: main's committed
  archive of the CI weekly of **2026-11-28** (commit `987d2ca`, rule version
  7, still scriptLattes-era Lattes data), the baseline before spec 043;
- the loose JSON exports of the local weekly of **2026-11-30** in
  `data/exports/*.json` (rule version 9, spec 043 data), the same data as the
  cache. A simulation over the cache reproduces its production counts exactly
  (4,412 rows, 4,523 links), so the predictions below are made on that data.

The scripts ran in the session scratchpad and are not committed.

---

## R1. Source of the productivity grant

**Decision**: `estrutura.cvdoc.BOLSA`, which every download already fetches.

**Findings (2026-11-30 cache)**: `BOLSA` is present in 13 of 435 CVs, always a
dict with three string keys `codModalidade`, `dscModalidade`, `codCategoria`
(never a list). Values: `DT` 5 (all with a category), `PQ` 5 (3 with category,
2 with an empty description and an empty category), `ATP` ("Apoio Técnico em
Extensão no País") 3. 3 descriptions carry a trailing space.

**Alternatives rejected**: the awards section (only 3 CVs mention
"produtividade", free text); `indicadores/preview` and
`informacoes-complementares` (another download per CV, not needed now that
`BOLSA` is known; spec 043 R12 had left them as follow-ups); the professional
activities free text (1 CV, outside the roster, mentions FAPES near
"produtividade").

## R2. Grant text rule

**Decision** (Clarifications Q2, Q3):

1. Read each of the three values through the converter's `_text()` (unescape,
   collapse whitespace, trim). Code compared upper-case.
2. A grant qualifies when the code is `PQ` or `DT`, or when the description,
   after `normalize_text`, starts with `produtividade`.
3. Description = the trimmed description, or, when empty, the standard one of
   the code: `PQ` → "Produtividade em Pesquisa", `DT` → "Produtividade Desen.
   Tec. e Extensão Inovadora" (the exact texts the API uses for these codes).
4. Text = `Bolsista de {description} do CNPq`, plus ` - Nível {category}` when
   the category is not empty.
5. Anything else (other modality, empty or missing block, not a dict) → `""`.
6. When `BOLSA` is a list (never seen), the first qualifying entry wins (spec
   edge case "first listed"); non-dict entries are skipped.

**Rationale**: three of the six grants of the committed June report are
byte-for-byte this form, and `generate_docentes_executive.py` prints the
value verbatim, so the report stays consistent. `BOLSA` is a CNPq block, so
"do CNPq" is accurate. The standard descriptions make the 2 empty `PQ` grants
readable instead of "Bolsista de  do CNPq".

**Alternatives rejected**: dropping "do CNPq" (Clarification Q2); a
placeholder level ("Nível ?") when the category is empty (the spec says omit);
keying on the description only (the 2 empty `PQ` grants would be lost).

**Expected**: 10 CVs get a text (8 with a level, 2 without), 3 `ATP` and 422
CVs without the block stay `""`. Of the 93 roster docentes, 68 are cached and
1 holds a productivity grant (SC-001 "at least 1").

## R3. Grants of other agencies (FAPES, FUNDECT)

**Decision**: not recovered; documented as a known limitation (Clarification
Q1, FR-014) in spec 043 D17, the spec 043 quickstart's known gaps and backlog
TD-064. No free text is parsed.

**Rationale**: no structured source in the fetched sections names them; free
text is unreliable and would invent grants.

## R4. Spec 043 record (FR-011)

**Decision**: add **D17** to the spec 043 table of intentional differences
(D14-D16 are taken), and point the D8 row and R12 to it instead of rewriting
history:

- D8 row: `bolsa_produtividade` removed from its field list, with "(grant: see
  D17, spec 044)".
- R12: a closing paragraph "Superseded by spec 044 (D17): the grant comes from
  `estrutura.cvdoc.BOLSA`."
- D17 row: field `informacoes_pessoais.bolsa_produtividade`; old = header
  text of the Lattes page; new = `BOLSA` text by the spec 044 rule, `""` for
  other grants; scale 10 of 435 CVs; why = CNPq block only, FAPES/state
  grants missing (R3).
- spec 043 data-model.md (personal-info table), contracts/lattes-json.md (the
  `bolsa_produtividade` row) and quickstart.md (known gaps) updated the same
  way; the converter comment cites D17.

**Rationale**: specs 036-043 append numbered decisions rather than rewrite
them, so readers of older PRs still find the old wording.

## R5. Production matching and lookup cost

**Decision**: `_find_production(session, title, year, type_id)` in
`src/flows/lattes/projects.py`:
`SELECT id, title FROM research_productions WHERE year = :y AND
production_type_id = :pti ORDER BY id`, then the first row whose
`normalize_text(title)` equals the item's; `None` when the item's title
normalizes to empty. No schema change.

**Rationale**:

- Same rule and shape as `_find_article` (spec 029), which the spec asks for
  (FR-005); column-only SQL, so the `lazy="joined"` author graph is never
  loaded (the psycopg2/libpq SIGSEGV of the comments).
- Cost measured on the 2026-11-30 data: 195 year + type buckets, the largest
  142 rows; a full rebuild scans about 160,000 stored titles in total, about
  2 s of `normalize_text` (1.4 s on the 11-28 archive). Incremental runs only
  touch changed CVs. Negligible next to the phase.

**Alternatives rejected**:

- a `normalized_title` column: the model belongs to `research-domain` /
  `eo_lib` (constitution II); it needs a library change and a migration for a
  2 s gain;
- a SQL function (`lower()`, `LIKE`) as a prefilter: not equivalent to
  `normalize_text` (accents, punctuation), and a registered SQLite function is
  not portable to PostgreSQL;
- an in-memory index for the run: a production rolled back with its CV
  (spec 021 document transactions, or the per-item `rollback`) can leave a
  stale id, and SQLite may reuse it for another row; the database is the only
  safe truth;
- fuzzy, prefix or containment matching (FR-013, Clarification Q4).

## R6. Survivor, links and blank titles

**Decision**:

- lowest id wins (`ORDER BY id`), FR-006;
- the existing `SELECT 1 FROM production_authors …` check stays before the
  insert, so each author is linked once, also when one CV lists the item twice
  (US2 scenario 4);
- a title that is empty after `normalize_text` never matches and always
  creates a row (FR-007). The parser already drops blank titles; none of the
  4,698 items of 2026-11-30 normalizes to empty, so this is a guard;
- year and type stay exact (FR-008). An item without a year is already left
  out by the converter (spec 043 D14); `year = NULL` would never match anyway.
- the stored title is the first copy's text; later copies do not rewrite it
  (same as articles).

## R7. Horizon ids and aliases (FR-009, FR-010)

**Finding**: `research_production_decision` builds
`production:h:{hash12(title, year, type_name)}` and the natural key
`_name_key(title, year, type_name)`, both with `normalize_text` on each part.
It already agrees with R5, so it is **not changed**.

Today the copies of a group share one hash; `resolve_collisions` gives each a
`~` + 6 hex suffix (all members of a colliding group are suffixed). On the
2026-11-30 export: 4,412 production ids, 109 suffixed, exactly the 109 rows of
the 53 groups, and the 53 shared natural keys are exactly those groups.

After the rebuild each group has one row, so its id is the unsuffixed
`production:h:{hash}`. In `HorizonIdAssigner.reconcile`, each old suffixed id
is no longer current; its history row carries the natural key, which now maps
to exactly one current id (`by_natural`), so it becomes an alias with reason
`rebuild` (losers and the survivor's own old suffixed id alike). Production
aliases already in the history (344 on 2026-11-30) are re-pointed through
`target_of`. Nothing is retired.

**Decision**: `HORIZON_RULE_VERSION` 9 → 10 with the comment of plan.md,
because ingestion changes which rows exist for unchanged documents
(docs/flows-and-entrypoints.md "When to bump"). Tests in
`tests/test_rule_version_guard.py`:

- `test_a_database_written_before_spec_043_needs_a_reset`: `== 9` → `>= 9`;
- `test_a_database_written_under_version_9_needs_no_reset` → renamed
  `test_a_database_written_before_spec_044_needs_a_reset`, asserting
  `HORIZON_RULE_VERSION == 10` and a reset;
- new `test_a_database_written_under_version_10_needs_no_reset`;
- `test_a_version_8_database_is_rebuilt_once_and_not_again` → version 9
  database, `== 10` (SC-005).

A test in `tests/test_horizon_id_assigner.py` style is added only if the
existing natural-key alias tests do not already cover "suffixed id → alias of
the unsuffixed survivor"; the tasks phase checks this.

**Alternatives rejected**: no bump (only the 53 groups' CVs that change for
other reasons would merge, and the rest would stay duplicated, against
constitution rule 3); changing the identity rule (it already matches).

## R8. Expected counts

On the 2026-11-30 data (local export = cache simulation):

| Measure | Before (rule 9) | After (rule 10) |
|---|---|---|
| CVs with `bolsa_produtividade` filled | 0 | 10 (8 with level, 2 without) |
| Roster docentes in the report box | 0 | 1 |
| `research_productions` rows | 4,412 | 4,356 (−56) |
| groups sharing normalized title + year + type | 53 (109 rows) | 0 |
| `production_authors` links | 4,523 | 4,505 (−18) |
| suffixed `research_production` horizon ids | 109 | 0 |
| new production aliases (reason `rebuild`) | n/a | 109 |

Groups: 50 of size 2, 3 of size 3; 39 with more than one distinct author, 14
with a single author. By type: `outras_producoes_tecnicas` 22, `patentes` 11,
`processos_tecnicas` 9, `trabalhos_tecnicos` 4, `entrevistas` 3,
`produtos_tecnologicos` 2, `programas_computador` 2.

**Note on 52 vs 53**: the handoff (and SC-002) counted 52 groups ignoring
case and punctuation but not accents; `normalize_text` also folds accents and
finds one more group. SC-002 is met when the count with `normalize_text` is 0.

On the 2026-11-28 archive (rule 7, scriptLattes data): 3,645 rows, 12 groups
(25 rows), 25 suffixed ids; after the rule, 3,632 rows and 3,756 links. That
archive is not what the next weekly will start from once spec 043 data is in
CI, so the 2026-11-30 numbers are the reference. A real run will differ by the
CV edits made since.

## R9. Tests (FR-012), synthetic only

- `tests/test_lattes_api_converter.py`: `_productivity_grant` over dicts built
  in the test (fake values): `PQ` + category, `DT` + category, `ATP` → `""`,
  `PQ` with empty description and category → "Bolsista de Produtividade em
  Pesquisa do CNPq", description with surrounding spaces, unknown code whose
  description starts with "Produtividade", missing/`None`/non-dict → `""`, a
  list whose first entry is not a productivity grant; one `convert_bundle`
  test with `BOLSA` injected into fixture 1's cvdoc; the D8 test drops
  `bolsa_produtividade` from its list (fixture 1 has no `BOLSA`, so
  `expected.json` stays valid).
- `tests/test_lattes_productions.py` (new): `_find_production` on in-memory
  SQLite (case/accents/punctuation match; different year or type does not;
  blank and punctuation-only titles never match; lowest id wins; none → None);
  the task with fake controllers on SQLite: two researchers with variant
  titles → 1 row, 2 links; one researcher listing it twice → 1 row, 1 link;
  different year → 2 rows.
- `tests/test_rule_version_guard.py`: R7.
- `tests/test_lattes_fixtures_synthetic.py` keeps passing (no new fixture
  file with an id).

## R10. Merge-time check

Same as spec 043 R13: if `main` holds a version other than 9 when this
branch merges, take the next free number, adjust the comment and the guard
tests. Skipping a number is harmless (only equality matters).
