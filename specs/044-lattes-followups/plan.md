# Implementation Plan: Lattes follow-ups (productivity grant and repeated productions)

**Branch**: `044-lattes-followups` | **Date**: 2026-11-30 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/044-lattes-followups/spec.md`

## Summary

Two small follow-ups of spec 043, found by comparing the local weekly run of
2026-11-30 with the committed exports.

1. **Productivity grant.** The converter writes
   `informacoes_pessoais.bolsa_produtividade = ""` for every CV (spec 043 D8,
   R12), so the docentes executive report lists no grant holder. The grant is
   already in every downloaded bundle: `estrutura.cvdoc.BOLSA`
   (`codModalidade`, `dscModalidade`, `codCategoria`). A pure helper in
   `src/core/logic/lattes_api_converter.py` builds the legacy text
   `Bolsista de {description} do CNPq - Nível {category}` for `PQ`, `DT` or a
   description starting with "Produtividade", and `""` otherwise. No download,
   no rebuild and no id change is needed for this part. Spec 043 records it as
   D17 (research R12 and the D8 row point to it).
2. **Repeated research productions.** `ingest_technical_productions_task`
   looks a production up by exact title, so co-authors who type a title with
   other capitals, accents or punctuation each create a row. A new
   `_find_production(session, title, year, type_id)` in
   `src/flows/lattes/projects.py`, built like `_find_article`, matches by
   `normalize_text` title + year + type with column-only SQL
   (`SELECT id, title … WHERE year = :y AND production_type_id = :pti ORDER BY
   id`, the title compared in Python). The lowest id wins, the author link is
   written once, a title that normalizes to empty never matches. No schema
   change (research R5).
3. **Rule version.** `HORIZON_RULE_VERSION` 9 → 10 with a "10 (branch 044)"
   comment, because ingestion changes which production rows exist. The
   research-production horizon id already hashes `normalize_text` of title,
   year and type name, so it needs no change: the old `~xxxxxx`-suffixed ids
   of the copies become `rebuild` aliases of the survivor's unsuffixed id
   through the shared natural key (research R7).

Expected on the 2026-11-30 data (research R8): 10 of 435 CVs get a grant text,
1 of them in the report roster; research productions 4,412 → 4,356 (53 groups,
56 extra rows), author links 4,523 → 4,505, suffixed production ids 109 → 0,
109 new production aliases.

## Technical Context

**Language/Version**: Python ≥3.12 (local `.venv`; CI per `weekly-etl.yml`)

**Primary Dependencies**: Prefect (flows), SQLAlchemy `text()` (column-only SQL), loguru; `normalize_text` from `src/core/logic/initiative_identity.py`. No new dependency.

**Storage**: SQLite `db/horizon.db` (PostgreSQL-compatible SQL kept); tables `research_productions`, `production_types`, `production_authors` unchanged; rebuilt once by the rule version.

**Testing**: pytest, offline, synthetic fixtures only (`tests/test_lattes_fixtures_synthetic.py`); in-memory SQLite for the lookup, as `tests/test_lattes_articles.py`.

**Target Platform**: GitHub Actions `ubuntu-latest` (weekly) and local Linux.

**Project Type**: ETL pipeline (Prefect flows + CLI `app.py`).

**Performance Goals**: the year + type lookup scans about 160,000 stored titles in a full rebuild of the 2026-11-30 data (largest year + type bucket: 142 rows), about 2 s of `normalize_text` in total; incremental runs touch only changed CVs.

**Constraints**: column-only SQL in the production lookup (ORM joins through the `lazy="joined"` author graph crash psycopg2/libpq); no change to the `research-domain` / `eo_lib` models; no real personal data in fixtures, logs or docs (counts only).

**Scale/Scope**: 435 CVs; 4,698 dated technical/patent items; about 4,400 stored productions.

No NEEDS CLARIFICATION remains (research.md R1-R10).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Ports & Adapters | Grant text is pure core logic in the converter (no adapter import). The lookup lives in the flow module next to `_find_article`, as today; no new adapter import in `src/core/logic`. | PASS (existing violation of spec 043, `strategies/lattes_projects.py`, not touched) |
| II. Domain-first | No new entity or column; the grant stays a field of the Lattes JSON; productions use the existing `research-domain` tables. | PASS |
| III. Prefect flows + Telegram | Same flows (`download_lattes_flow`, `ingest_lattes_projects_flow`); no new script that ingests. | PASS |
| IV. Audit-driven | The `Technical productions: N created` log line stays; quickstart adds offline counts (groups by normalized key = 0, alias counts) before and after. | PASS |
| V. LGPD | Grant text holds no CPF, phone or e-mail; analysis scripts print counts only; fixtures synthetic. | PASS |
| Data integrity 1-3 | Rule version 10 forces one rebuild; the lookup is deterministic (lowest id, ordered SQL); a second run writes nothing (links checked before insert). | PASS |
| Data integrity 4 (identity history) | Old suffixed ids resolve by natural key to the survivor (`rebuild` aliases); existing production aliases are re-pointed. | PASS |
| Data integrity 5-6 | No change to downloads, caches or provenance. | PASS |
| Quality gate | `make ci-check`; new tests for the grant, the lookup, the task and the guard. | PASS (to verify at implementation) |

Post-design re-check (after Phase 1): unchanged, all PASS.

## Project Structure

### Documentation (this feature)

```text
specs/044-lattes-followups/
├── spec.md
├── plan.md              # this file
├── research.md          # R1-R10: grant source, text rule, FAPES gap, spec 043 update, matching, lookup cost, ids and aliases, expected counts, tests, merge check
├── data-model.md        # grant text, production identity, author link, horizon id and alias
├── quickstart.md
├── contracts/
│   ├── productivity-grant.md   # BOLSA → bolsa_produtividade (table of cases)
│   └── production-matching.md  # _find_production and the task contract; rule version and aliases
├── checklists/
└── tasks.md             # /speckit-tasks (not created here)
```

### Source Code (repository root)

```text
src/
├── core/logic/
│   ├── lattes_api_converter.py   # EDIT _productivity_grant(cvdoc) + _STANDARD_GRANTS; _personal_info uses it; comment D17
│   └── horizon_identity.py       # EDIT HORIZON_RULE_VERSION = 10 (+ "10 (branch 044)" comment)
├── flows/lattes/
│   └── projects.py               # EDIT _find_production(); ingest_technical_productions_task uses it; docstring
└── scripts/
    └── generate_docentes_executive.py  # unchanged (reads the field verbatim)

tests/
├── fixtures/lattes_api/                # unchanged: fixture 1 has no BOLSA → "" (expected.json stays valid)
├── test_lattes_api_converter.py  # EDIT D8 test drops bolsa_produtividade; new grant cases built in the test
│                                 #      (PQ, DT, ATP, empty PQ, untrimmed, missing, list, convert_bundle end to end)
├── test_lattes_productions.py    # NEW _find_production cases + task merge cases (in-memory SQLite)
└── test_rule_version_guard.py    # EDIT 9 → 10 cases

specs/043-lattes-new-portal/research.md, data-model.md, quickstart.md, contracts/lattes-json.md  # EDIT D8/R12 → D17 (FR-011, FR-014)
docs/backlog.md                   # EDIT TD-064 (non-CNPq grants missing), TD-065 (near-duplicate productions beyond normalize_text)
```

**Structure Decision**: single project, existing layout. The lookup sits next
to `_find_article` in the flow module, where the articles precedent lives and
where its test module imports it from.

## Design notes

### Grant (lattes_api_converter.py)

```python
_STANDARD_GRANTS = {
    "PQ": "Produtividade em Pesquisa",
    "DT": "Produtividade Desen. Tec. e Extensão Inovadora",
}

def _productivity_grant(cvdoc) -> str:
    """Spec 044 (D17): the CNPq productivity grant of BOLSA in the legacy
    scriptLattes text, or "" for any other grant or none."""
```

`BOLSA` may be a dict (the only form seen) or a list (defensive: the first
qualifying entry wins). Each value goes through `_text()` (unescape, collapse
whitespace, trim). Rules in contracts/productivity-grant.md.

### Production lookup (projects.py)

```python
def _find_production(session, title, year, type_id) -> Optional[int]:
    name = normalize_text(title)
    if not name:
        return None
    rows = session.execute(
        text("SELECT id, title FROM research_productions "
             "WHERE year = :y AND production_type_id = :pti ORDER BY id"),
        {"y": year, "pti": type_id},
    ).fetchall()
    for row in rows:
        if normalize_text(row[1]) == name:
            return row[0]
    return None
```

The task keeps the column-only comment (lazy="joined", psycopg2), calls
`_find_production` in place of the exact-title query, and keeps the
`SELECT 1 … production_authors` check before the insert, so a CV that lists
the item twice links its author once.

### Rule version

```
# 10 (branch 044): technical and patent productions are matched by the
# normalized title, year and type, so copies typed with other capitals,
# accents or punctuation are merged by one rebuild.
HORIZON_RULE_VERSION = 10
```

Merge-time check: if `main` moved past 9 before this merges, take the next
number and adjust the guard tests (research R10).

## Complexity Tracking

No new violation. The existing principle I violation of spec 043
(`strategies/lattes_projects.py` importing the parser adapter) is untouched.
