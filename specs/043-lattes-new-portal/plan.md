# Implementation Plan: Lattes downloads after the CNPq portal change

**Branch**: `043-lattes-new-portal` | **Date**: 2026-11-26 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/043-lattes-new-portal/spec.md`

## Summary

Every Lattes download fails since `lattes.cnpq.br/<id16>` redirects to the new
Angular portal and scriptLattes can no longer find the 10-character id. The fix
replaces the scriptLattes path (Playwright page scraping, then the HTML-to-JSON
step `executar_scriptLattes`) with:

1. an HTTP client for the public API `busca-cv-lattes-api.cnpq.br`, keyed by
   the 16-digit id. It makes 9 GETs per CV (`estrutura` + 8 `secao.xml`
   sections) and stores one JSON bundle per CV in `cache/lattes_api/<id16>`,
   behind the existing `LattesDownloader(lattes_id, directory)` seam, so the
   specs 021/023/024/025 cache, rotation, early stop, retry and access-check
   behaviour stays as it is;
2. a pure converter from the bundle (standard Lattes XML) into the scriptLattes
   JSON shape that `LattesParser` and the report scripts already read. It is
   equal for every read field, except for 13 documented intentional
   differences and 4 old values reproduced on purpose to keep horizon ids
   stable;
3. `is_curriculum_bundle` in place of the old title check;
4. a loud total failure: the phase exits 1 when ≥1 CV was attempted and none
   succeeded, after writing the JSON of the stored copies; it stays
   non-critical;
5. `HORIZON_RULE_VERSION` → 9 (8 if 042 has not merged), so the database is
   rebuilt once;
6. removing scriptLattes completely, including the `requirements.txt` /
   `pyproject.toml` pin.

A prototype run on 3 real CVs gave equal personal info, degrees, advisors,
project sets, article sets and advisorship natures, and 132/144 equal
advisorship keys. Every remaining difference is explained (research.md R6-R9).

## Technical Context

**Language/Version**: Python ≥3.12 (local `.venv` on 3.14; CI per `weekly-etl.yml`)

**Primary Dependencies**: Prefect (flows), `requests` (already pinned; new use), `xml.etree.ElementTree` and `html` (stdlib), loguru. **Removed**: `scriptLattes` (git pin v0.8.0). Playwright stays for SigPesq.

**Storage**: files only: `cache/lattes_api/<id16>` (raw bundles, in the spec 022/029 state bundle), `data/raw/lattes/download_manifest.json` (unchanged), `data/lattes_json/*.json` (generated); SQLite `db/horizon.db` rebuilt once by the rule version.

**Testing**: pytest, offline; synthetic fixtures in `tests/fixtures/lattes_api/`; a fake `requests` session; a `conftest.py` guard that blocks real HTTP.

**Target Platform**: GitHub Actions `ubuntu-latest` (weekly) and local Linux.

**Project Type**: ETL pipeline (Prefect flows + CLI `app.py`).

**Performance Goals**: rotation run ≤ 11.6 min (1.5 × the 7.7 min pre-outage median, SC-006); projected 1.5-2.5 min. First run (435 new CVs, about 3900 calls) projected at 6-10 min, against the 90 min phase timeout.

**Constraints**: unknown API rate limits (none seen); 3 workers, 2 attempts, 30 s retry sleep, early stop after 5; `Retry-After` honoured (capped at 300 s); no CV content in logs (spec 029); no real personal data in fixtures (FR-010).

**Scale/Scope**: 435 listed CVs; bundles about 0.2-0.75 MB (about 150 MB total).

No NEEDS CLARIFICATION remains (research.md R1-R15).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Ports & Adapters | New port `src/core/ports/lattes_source.py`; HTTP in `src/adapters/sources/lattes_api_client.py`; converter, bundle check and total-failure rule are pure core logic with no adapter import; the flow does the wiring. | PASS (one existing violation recorded below, not made worse) |
| II. Domain-first | No new entity; the converter feeds the existing parser, which maps to `research-domain` entities. | PASS |
| III. Prefect flows + Telegram | Still `download_lattes_flow` with `telegram_flow_state_handlers()`; total failure makes the flow Failed, so the Failed hook fires. `compare_lattes_conversion` is a read-only `src/scripts` utility. | PASS |
| IV. Audit-driven | Counts line kept; new `converted lattes:` line; verification script with counts; `finish_lattes_listing` still marks missing CVs as failed downloads. | PASS |
| V. LGPD | Resume still goes through `scrub_pii_deep` in `projects.py` (unchanged); logs name ids and counts only; fixtures synthetic; the verification script prints counts by default and writes nothing under `data/exports`/`data/reports`. | PASS |
| Data integrity 1-3 (persistent, idempotent, re-creatable) | Rule version bump forces one rebuild; converter is deterministic (sorted by document order, no clock in the JSON). | PASS |
| Data integrity 4 (identity history) | B1-B4 reproduced so identity keys of advisorships and educations do not move; D1-D6 fix values that never matched, handled by the rebuild and the alias relink. | PASS |
| Data integrity 5 (raw inputs) | Bundle written only when complete, moved into place in one step; refresh replaces only on success; old HTML deleted per id only after its new bundle is stored. | PASS |
| Data integrity 6 (provenance) | Manifest dates unchanged; `downloaded_at` also in the bundle; `atualizacao_cv` kept for spec 030 claims. | PASS |
| Quality gate | `make ci-check` must pass; new flow behaviour has tests. | PASS (to verify at implementation) |

Post-design re-check (after Phase 1): unchanged, all PASS.

## Project Structure

### Documentation (this feature)

```text
specs/043-lattes-new-portal/
├── spec.md
├── plan.md              # this file
├── research.md          # R1-R15: API, timing, failure classes, bundle, converter, differences D1-D13, B1-B4, rule version, scriptLattes review
├── data-model.md        # bundle, field mapping tables, outcomes, fixtures
├── quickstart.md
├── contracts/
│   ├── lattes-api.md            # endpoints, classification, env knobs
│   ├── lattes-json.md           # keys the readers read (tier 1/2)
│   └── lattes-download-phase.md # steps, exit status, log lines
├── checklists/
└── tasks.md             # /speckit-tasks (not created here)
```

### Source Code (repository root)

```text
src/
├── core/
│   ├── ports/
│   │   └── lattes_source.py              # NEW  ILattesCurriculumSource, LattesBundle type
│   └── logic/
│       ├── lattes_bundle.py              # NEW  bundle (de)serialization, is_curriculum_bundle, json file name
│       ├── lattes_api_converter.py       # NEW  convert_bundle() + text rules + label tables (B1-B4)
│       ├── raw_rotation.py               # EDIT is_total_failure(counts)
│       ├── horizon_identity.py           # EDIT HORIZON_RULE_VERSION = 9 (+ comment "9 (branch 043)")
│       ├── lattes_generators.py          # EDIT drop LattesConfigGenerator; keep LattesListGenerator
│       └── strategies/
│           └── script_lattes_mock.py     # DELETE (unused)
├── adapters/sources/
│   ├── lattes_api_client.py              # NEW  requests client, classification, Retry-After, atomic write
│   └── lattes_parser.py                  # EDIT docstring only
├── flows/lattes/
│   ├── download.py                       # EDIT API downloader in place of scriptLattes; cache/lattes_api; old-HTML purge;
│   │                                     #      convert step; total failure; HORIZON_LATTES_SAMPLE; drop Playwright check
│   ├── complete.py, complete_projects.py # EDIT docstrings
│   └── cv_document.py                    # EDIT comment
└── scripts/
    ├── compare_lattes_conversion.py      # NEW  local-only verification (counts)
    └── generate_docentes_executive.py    # EDIT comment

tests/
├── fixtures/lattes_api/                  # NEW  synthetic bundles + expected JSON (data-model §4)
├── lattes_api_fakes.py                   # NEW  fake session, bundle builder for rotation tests
├── conftest.py                           # EDIT block real HTTP in unit tests
├── test_lattes_api_converter.py          # NEW  mapping, B1-B4, D1-D6, text rules, parser equality
├── test_lattes_api_client.py             # NEW  200/204/HTML/429+Retry-After/5xx/timeout/4xx/partial → nothing written
├── test_lattes_bundle.py                 # NEW  is_curriculum_bundle cases
├── test_lattes_total_failure.py          # NEW  phase exit 1 / 0 cases, JSON written before raise
├── test_download_lattes_flow.py          # EDIT drop scriptLattes tests; flow uses API downloader + converter
├── test_lattes_rotation.py               # EDIT bundle in place of the HTML page helper
├── test_lattes_access_check_retry.py     # EDIT same
├── test_lattes_early_stop.py             # EDIT same
├── test_lattes_generators.py             # EDIT drop config generator test
└── test_idempotent_rerun.py              # EDIT comment

requirements.txt, pyproject.toml          # EDIT remove scriptLattes pin
Makefile                                  # EDIT ingest-lattes-download help text
README.md, docs/flows-and-entrypoints.md, docs/operations/automation.md, .github/workflows/weekly-etl.yml (comment)  # EDIT prose
```

**Structure Decision**: single project, existing layout. New code goes where
the constitution puts it (port / adapter / core logic / flow). The flow keeps
its public functions (`prefetch_lattes_cache`, `refresh_lattes_cache`,
`rotate_lattes_downloads`, `download_lattes_flow`) and the `LattesDownloader`
seam, so the specs 023-025 tests need only a new payload helper.

## Design notes

### Download path (download.py)

- `api_downloader(lattes_id, directory)`: calls
  `LattesApiClient.fetch(lattes_id)` (the 9 requests, per-CV attempts, the
  classification of contracts/lattes-api.md), then `write_bundle(directory,
  bundle)` (temporary file, then `os.replace`). It replaces
  `_script_lattes_downloader` and `patch_script_lattes_runtime` as the default
  when `downloader is None`.
- `_download_lattes_to_cache` / `refresh_one`: `is_curriculum_page(path)` →
  `is_curriculum_bundle(path, lattes_id)`; error class
  `ScriptLattesRuntimeError` → `LattesDownloadError` (`AccessCheckPage` keeps
  its name and meaning).
- `download_lattes_flow`: `cache_dir = cache/lattes_api`; after rotation,
  `purge_old_html(cache/, stored ids)`; `write_lattes_json(cache_dir,
  output_dir, list_path)`; then `if is_total_failure(counts): raise
  LattesTotalFailure(...)`. `rotate_lattes_downloads` already returns `counts`.
  The flow keeps it.
- `HORIZON_LATTES_SAMPLE=N` (≤10) caps `plan.to_download` to its first N for
  the measurement run, and logs per CV: calls, bytes, seconds.

### Converter (lattes_api_converter.py)

`convert_bundle(bundle) -> dict`, pure and deterministic. One function per
section, sharing `_text()` (unescape until stable, cp1252 C1 map, collapse
whitespace) and `_institution_label()`. Label tables and B1-B4 are module
constants with a comment citing research R7. The mapping is in data-model.md
§2.

### Rule version

Set to 9 with the comment of research R13. Merge check (task): if `main` still
has 7 when this merges, use 8 and tell 042 to rebase to 9.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Existing: `src/core/logic/strategies/lattes_projects.py` imports `src.adapters.sources.lattes_parser` (principle I) | Not introduced here; FR-002 forbids reader changes in this spec | Moving `LattesParser` to core is a reader refactor, out of scope; recorded for a follow-up |
| B1-B4: old odd values reproduced on purpose (truncated institutions, "andamento em" course names) | Keeps advisorship and education identity keys, and so horizon ids, stable while the transport changes (constitution rule 4) | Fixing them now would churn ids for thousands of records in an outage fix; it needs its own spec, rule version and alias plan |
