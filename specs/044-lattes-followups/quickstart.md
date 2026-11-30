# Quickstart: validate spec 044

**Feature**: `044-lattes-followups`

No weekly, `full-refresh` or `db-reset` starts without the maintainer's
go-ahead. Back up `db/horizon.db` and `data/` before any local run that
writes. Do not use `uv run` in this checkout; call `.venv/bin/python`
directly (it has CI's black 24.10.0 and isort 5.13.2). Print counts only,
never names or titles.

## 1. Unit tests

```bash
.venv/bin/python -m pytest tests/test_lattes_api_converter.py tests/test_lattes_productions.py tests/test_rule_version_guard.py tests/test_lattes_articles.py tests/test_lattes_fixtures_synthetic.py -q
```

Then the full suite (`.venv/bin/python -m pytest -q`), and black, isort and
flake8 on the touched `.py` files (`make ci-check` before merging).

## 2. Grant, offline (no rebuild needed)

A scratchpad script converts every bundle of `cache/lattes_api/` with
`convert_bundle` and counts `bolsa_produtividade`:

| Check | Expected (cache of 2026-11-30) |
|---|---|
| CVs with a grant text | 10 of 435 |
| ... with " - Nível " | 8 |
| `ATP` blocks → `""` | 3 |
| roster docentes (`ROSTER_IDS`) with a grant | 1 of 68 cached |

No new download is needed: the download phase's convert step
(`write_lattes_json` in `src/flows/lattes/download.py`) rewrites
`data/lattes_json/` from the cache. After it, `make report-docentes-exec`
shows the box with 1 docente instead of "Nenhum bolsista de produtividade
identificado". The regenerated report is not committed unless the maintainer
asks.

## 3. Baseline (before), 2026-11-30 local export

Over `data/exports/research_productions_canonical.json`,
`production_authors_canonical.json` and `horizon_ids_canonical.json`:

| Check | Expected before |
|---|---|
| productions / links | 4,412 / 4,523 |
| groups by `normalize_text` title + year + type | 53 (109 rows) |
| suffixed `research_production` ids | 109 |
| `rule_version` | 9 |

## 4. After the first weekly at rule version 10

```bash
make weekly-flows   # first run: rule version 9 → 10, database rebuilt once
make weekly-flows   # second run: no rebuild (SC-005), nothing reprocessed
```

| Check | Expected after (± CV edits since 2026-11-30) |
|---|---|
| groups by `normalize_text` title + year + type | 0 (SC-002) |
| productions / links | about 4,356 / 4,505 |
| suffixed `research_production` ids | 0 |
| every old suffixed production id in `horizon_id_aliases_canonical.json` | yes, reason `rebuild`, target unsuffixed (SC-004) |
| retired production aliases | 0 new |
| `rule_version` in `horizon_ids_canonical.json` | 10 |

## Known gaps after this spec

- Grants of other agencies (FAPES/CNPq, FUNDECT/CNPq) are not in the CNPq
  `BOLSA` block and stay missing from the report (spec 043 D17, TD-064). The
  report's "(CNPq/FAPES)" label is unchanged.
- Near-duplicate productions that differ beyond accents, case, punctuation
  and spacing stay separate (FR-013, TD-065).
