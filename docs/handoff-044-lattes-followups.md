# Handoff: Lattes follow-ups after spec 043 (proposed spec 044)

Written 2026-11-30 on `main` at `55dec98`, after PR #117 (spec 042) and PR #118
(spec 043) were merged. `HORIZON_RULE_VERSION` on `main` is 9.

Two problems were found while checking the local weekly run of 2026-11-30
against the committed export of 2026-11-23. Both are small, but the second one
changes stored entities and their horizon ids, so it needs a rule-version bump.

## 1. The productivity grant (PQ/DT) is always empty

### What happens

Spec 043 writes `informacoes_pessoais.bolsa_produtividade = ""` for every CV
(`specs/043-lattes-new-portal/research.md`, D8 and R12). scriptLattes read it
from the header of the old Lattes page, for example
`Bolsista de Produtividade Desen. Tec. e Extensão Inovadora do CNPq - Nível 2`.

### Impact

- The only reader is `src/scripts/generate_docentes_executive.py` (around line
  245). It lists the docentes with a grant in the box "Bolsistas de
  produtividade".
- That report runs only by hand (`make report-docentes-exec`), not in the
  weekly run. The committed copy, `data/exports/formandos/docentes_executivo.html`,
  is from 2026-06-28 and shows 6 roster docentes with a grant.
- Regenerated now, it would show 0 and "Nenhum bolsista de produtividade
  identificado".
- No export, mart, graph or ingest reads the field.

### Where the data is

The API already returns the grant in the `estrutura` call that every download
makes: `estrutura.cvdoc.BOLSA`, a dict with `codModalidade`, `dscModalidade`
and `codCategoria`. In the 435 cached bundles of 2026-11-30 (`cache/lattes_api/`):

| `codModalidade` | `dscModalidade` | `codCategoria` values | CVs |
|---|---|---|---|
| `DT` | `Produtividade Desen. Tec. e Extensão Inovadora` | `2`, `C`, `1D` | 5 |
| `PQ` | `Produtividade em Pesquisa` | `C` | 3 |
| (other) | `Apoio Técnico em Extensão no País` | | 3 |
| (empty) | | | 2 |

Only 1 of the 93 docentes in `ROSTER_IDS` has a productivity grant there,
against 6 in the June report. The June list includes a `FAPES/CNPq - Nível C`
grant. The CNPq `BOLSA` block may list CNPq grants only, and some grants may
have ended since June. The spec must find out which, without promising the old
count.

The awards section (`premios-titulos`) is not a reliable source: only 3 CVs
mention "produtividade" there.

### Proposed fix

In `src/core/logic/lattes_api_converter.py`, fill `bolsa_produtividade` from
`BOLSA` when the modality is a productivity grant (`PQ`, `DT`, or a
`dscModalidade` starting with `Produtividade`), in the old text form:
`Bolsista de {dscModalidade} do CNPq - Nível {codCategoria}`. Leave it empty
for other grants (`Apoio Técnico…`). Update D8 and R12 of spec 043, or add a
D17. This needs no new download, no rebuild and no horizon id change.

## 2. One research production stored several times

### What happens

`ingest_technical_productions_task` in `src/flows/lattes/projects.py` (around
line 967) looks a production up with
`WHERE title = :t AND year = :y AND production_type_id = :pti`, an exact title
match. Co-authors often type the same title with different capitals or
punctuation, so each CV creates its own row.

Articles do not have this problem: `_find_article` in the same file matches by
`normalize_text(title)` and year, and by DOI.

### Impact (export of 2026-11-30 vs 2026-11-23)

- 54 rows in `research_productions_canonical.json` repeat another row's title
  when case and punctuation are ignored, with the same year and type: 52
  groups. On 2026-11-23 there were 12.
- In 35 groups, the copies belong to different IFES authors, so the table does
  not show that they are co-authors. In 17, one author lists the same item
  twice with slightly different titles.
- By type: 22 `outras_producoes_tecnicas`, 11 `patentes`, 9
  `processos_tecnicas`, 4 `trabalhos_tecnicos`, 3 `entrevistas`, 2
  `produtos_tecnologicos`, 1 `programas_computador`.
- The rise since 2026-11-23 comes from spec 043, which brings patents and
  registered software that scriptLattes never read. Co-inventors all list them.
- Readers: only the canonical export (`research_productions_canonical.json`,
  `production_authors_canonical.json`) and the horizon id assignment
  (`src/adapters/database/horizon_id_store.py`, natural key title + year +
  type). No graph, mart or report reads these tables. The docentes report
  counts technical production from the Lattes JSON, so it is not affected.

### Proposed fix

Match productions like articles: the same `normalize_text` title, the same
year and the same type are the same production. Keep the lowest id. Co-authors
then link to one row through `production_authors`.

This changes which productions exist and their horizon ids. Under the
constitution (Data Integrity rule 3) that needs `HORIZON_RULE_VERSION` 9 → 10,
so the weekly run rebuilds the database once and the old ids become aliases,
as in specs 036, 041, 042 and 043.

Check that the horizon id natural key for `research_production` agrees with the
new matching (normalized title), so two copies cannot keep two ids.

## Tests

- Converter: a synthetic `estrutura` with `BOLSA` PQ, DT, another modality and
  none, giving the right text or `""`.
- Ingest: two CVs whose productions differ only in capitals and punctuation
  give one production with two authors. Different years or types stay
  separate. A blank title never matches.
- Rule-version guard: a version 9 database needs a reset, a version 10 one
  does not.
- Fixtures must stay synthetic (`tests/test_lattes_fixtures_synthetic.py`).

## Local state on 2026-11-30

- `.venv` has black 24.10.0 and isort 5.13.2, the same as CI, which checks the
  changed `.py` files only.
- `cache/lattes_api/` has the 435 bundles of 2026-11-30 and can be read
  offline for counts. Do not copy real names or values into the repo.
- Do not use `uv run`: it deletes `.venv`. Use `.venv/bin/python`.
- Do not commit `data/exports/*.zip`; the weekly CI run publishes them.
