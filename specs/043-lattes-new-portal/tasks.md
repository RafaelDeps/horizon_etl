---

description: "Task list for spec 043 Lattes downloads after the CNPq portal change"
---

# Tasks: Lattes downloads after the CNPq portal change

**Input**: Design documents from `/specs/043-lattes-new-portal/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Requested (FR-010, SC-004). In every story the tests come first and must fail before implementation. All tests run offline (conftest blocks real HTTP).

**Execution**: Strictly sequential, in ID order, one atomic task at a time. Tasks marked [P] touch only separate prose files and are the only ones that may run in parallel. Python is `/home/henriq/Projects/gith/horizon_etl/.venv/bin/python` (no `uv run`). Never stage `data/exports/*.zip`; do not push.

## Format: `- [ ] [TaskID] [P?] [Story?] Description`


## Phase 1: Setup

- [X] T001 Verify pytest, black, isort and flake8 are installed in `.venv` (`.venv/bin/python -m pytest --version`, `-m black --version`, `-m isort --version`, `-m flake8 --version`); install any missing one with `.venv/bin/python -m pip install` and make sure it is listed in the dev extras of `pyproject.toml`.
- [X] T002 Run the baseline `.venv/bin/python -m pytest -q` and record the pass count in the task notes, so later regressions are attributable (do not use `uv run`).
- [X] T003 Run `git grep -n "import scriptLattes\|from scriptLattes"` and confirm the only hits are `src/flows/lattes/download.py` and `tests/test_download_lattes_flow.py` (research R14); record any other hit as a plan gap.
- [X] T004 Run `git grep -n "cache/\|lattes_api" -- .github Makefile src/scripts src/flows/orchestrator* scripts` and list every place that hardcodes the Lattes HTML cache location `cache/<id16>` (state bundle of specs 022/029, seal, restore, purge); note which need the new `cache/lattes_api` path (feeds T030).
- [X] T005 Create the empty package files needed by the plan: `src/core/ports/lattes_source.py`, `src/core/logic/lattes_bundle.py`, `src/core/logic/lattes_api_converter.py`, `src/adapters/sources/lattes_api_client.py` each with only a module docstring (no logic), and confirm `.venv/bin/python -c "import src.core.ports.lattes_source"` works.

**Checkpoint**: phase tests green before moving on.

---

## Phase 2: Foundational (fixtures, test guard, shared types)

- [X] T006 Create synthetic fixture `tests/fixtures/lattes_api/0000000000000001/estrutura.json` per data-model.md section 4: `{"cvid": ..., "cvdoc": "<JSON string>"}` for the invented person "Pessoa Exemplo Um", id `0000000000000001`, `DATA-ATUALIZACAO` `01022026`, with `NUMERO-IDENTIFICADOR`, `DADOS-GERAIS.NOME-COMPLETO`, `NOME-EM-CITACOES-BIBLIOGRAFICAS`, `RESUMO-CV.TEXTO-RESUMO-CV-RH`. No real name, id or text.
- [X] T007 Create synthetic `tests/fixtures/lattes_api/0000000000000001/formacao.xml` and `areas-atuacao.xml`, `idiomas.xml`, `premios-titulos.xml` (two languages, one area, awards with and without entity) covering every degree tag/status including in-progress and interrupted, an advisor `Orientador: Não se aplica`, and an institution with an agency (B1 case); all invented data.
- [X] T008 Create synthetic `tests/fixtures/lattes_api/0000000000000001/atuacoes.xml` with projects of each nature including `OUTRA`, a responsible flag, an empty-named financier, a double-escaped `&amp;amp;`, a `&amp;#10;` line break and a `\x93...\x94` pair; invented data.
- [X] T009 Create synthetic `tests/fixtures/lattes_api/0000000000000001/producoes.xml` with an article with DOI and pages, a full event paper and an abstract-only event paper, registered and unregistered software; invented data.
- [X] T010 Create synthetic `tests/fixtures/lattes_api/0000000000000001/orientacoes.xml` (one advisorship of every bucket, concluded and in progress, including the B2 "other nature" in-progress item) and `bancas.xml` (one banca of each kind); invented data.
- [X] T011 Create `tests/fixtures/lattes_api/0000000000000002/` as an empty-sections CV (valid `estrutura.json`, all 8 section files empty bodies), `tests/fixtures/lattes_api/html_access_check.html` (short page with a `recaptcha` script tag) and `tests/fixtures/lattes_api/estrutura_500.json` (500 body of an unknown id).
- [X] T012 Write by hand `tests/fixtures/lattes_api/0000000000000001/expected.json`: the scriptLattes-shaped JSON from the rules of data-model.md section 2 (including B1-B4 reproductions and D1-D6 fixes of research R7/R8), keys listed in `specs/043-lattes-new-portal/contracts/lattes-json.md`.
- [X] T013 Add a fixture sanity test `tests/test_lattes_fixtures_synthetic.py` that asserts every id under `tests/fixtures/lattes_api/` is `0000000000000001` or `0000000000000002` and that no fixture file contains a 16-digit id other than those or any CPF-like pattern (`\d{3}\.\d{3}\.\d{3}-\d{2}`); run it and see it pass.
- [X] T014 Edit `tests/conftest.py`: add an autouse fixture that blocks real HTTP in unit tests (monkeypatch `socket.socket.connect` and `requests.sessions.Session.send` to raise a clear `RuntimeError` naming the URL), with an opt-out marker `@pytest.mark.allow_network` registered in `pyproject.toml`; confirm the existing suite still passes.
- [X] T015 Add a test in `tests/test_conftest_blocks_http.py` that `requests.get("https://busca-cv-lattes-api.cnpq.br/")` raises under the guard; run it.
- [X] T016 Define in `src/core/ports/lattes_source.py` the `LattesBundle` type (dataclass: `lattes_id`, `downloaded_at`, `estrutura` dict, `sections` dict[str, str] with the 8 section names as constant `SECTION_NAMES`) and the `ILattesCurriculumSource` Protocol with `fetch(lattes_id) -> LattesBundle`, plus the exceptions `LattesDownloadError`, `AccessCheckPage(LattesDownloadError)`, `CurriculumUnavailable(LattesDownloadError)` per contracts/lattes-api.md. Bundle layout per data-model.md section 1.
- [X] T017 Create `tests/lattes_api_fakes.py`: a `FakeSession` (scripted responses per URL: status, headers, body, or exception; records calls) and `make_bundle(lattes_id)` / `write_fake_bundle(directory, lattes_id)` helpers that build a valid bundle from the synthetic fixtures; to be shared by the client, rotation, access-check and early-stop tests.

**Checkpoint**: phase tests green before moving on.

---

## Phase 3: User Story 1 - Lattes CVs are collected again (P1) MVP

- [X] T018 [US1] Write failing tests `tests/test_lattes_bundle.py` for `is_curriculum_bundle(path, lattes_id)` and bundle (de)serialization (`write_bundle` atomic via temp file + `os.replace`, `read_bundle`, JSON file name helper): valid bundle, wrong id, missing section, empty name, all sections empty, corrupt file, access-check HTML, absent file.
- [X] T019 [US1] Implement `src/core/logic/lattes_bundle.py` (`write_bundle`, `read_bundle`, `is_curriculum_bundle`, json file name) with no adapter imports, until `tests/test_lattes_bundle.py` passes.
- [X] T020 [US1] Write failing tests `tests/test_lattes_api_client.py` using `FakeSession`: 200 ok (9 GETs in order, bundle returned), 204 section kept as empty string, 200 empty root, HTML content type and `recaptcha` body raise `AccessCheckPage`, 429 with `Retry-After` (seconds and HTTP-date, capped at 300 s, sleep injected) then success on attempt 2, 5xx and timeout retried the whole CV up to `HORIZON_LATTES_DOWNLOAD_MAX_ATTEMPTS`, 4xx other than 429 raises `CurriculumUnavailable` without retry, unparseable body, missing `cvdoc`, id mismatch, empty name, all 8 sections empty, partial failure leaves nothing written (FR-009), `HORIZON_LATTES_API_BASE` override, section names constant covered.
- [X] T021 [US1] Implement `src/adapters/sources/lattes_api_client.py`: `LattesApiClient` implementing `ILattesCurriculumSource` with `requests`, headers and 10 s/60 s timeouts of contracts/lattes-api.md, classification table, `Retry-After` handling, per-CV attempts, injected sleep and session; no CV content in logs (spec 029). Until `tests/test_lattes_api_client.py` passes.
- [X] T022 [US1] Write failing tests `tests/test_lattes_api_converter.py` (part 1: personal info, `formacao_academica`, `atuacao_profissional`, projects of the three kinds, awards, languages, areas) comparing `convert_bundle(bundle)` for fixture `0000000000000001` with `expected.json` for those keys; include text rules (unescape until stable, cp1252 C1 map, whitespace collapse).
- [X] T023 [US1] Write failing tests in `tests/test_lattes_api_converter.py` (part 2: production, `orientacoes` buckets, bancas) plus B1-B4 reproduced values and D1-D6 fixes (research R7/R8), determinism (two calls equal, no clock in output) and the 13 documented intentional differences as named test cases.
- [X] T024 [US1] Write failing parser-equality test in `tests/test_lattes_api_converter.py`: feed the converted JSON of the fixture to `LattesParser` (`src/adapters/sources/lattes_parser.py`) and assert the parsed projects, education, advisorships and articles match the expected sets (FR-002), and that the advisor "Não se aplica" is rejected by the spec 042 person-name rules (FR-006, US1 scenario 3).
- [X] T025 [US1] Implement `src/core/logic/lattes_api_converter.py`: `_text()`, `_institution_label()`, label tables and B1-B4 constants with a comment citing research R7, one function per section, and `convert_bundle(bundle) -> dict`, following data-model.md section 2. Until the converter tests (parts 1, 2 and parser equality) pass.
- [X] T026 [US1] Write failing tests in `tests/test_download_lattes_flow.py` (new section, offline via `FakeSession`/fake downloader): the default downloader writes the bundle to `cache/lattes_api/<id16>`; the flow converts every stored bundle into `data/lattes_json/<name>.json` (directory emptied first); a conversion error on one CV is logged by id and skips only that CV; log line `converted lattes: files=N skipped=M`; old `cache/<id16>` HTML is deleted per id only after its new bundle is stored.
- [X] T027 [US1] Edit `src/flows/lattes/download.py`: add `api_downloader(lattes_id, directory)` (`LattesApiClient.fetch` then `write_bundle`) as the default when `downloader is None`; switch `_download_lattes_to_cache` / `refresh_one` from `is_curriculum_page` to `is_curriculum_bundle(path, lattes_id)`; rename `ScriptLattesRuntimeError` to `LattesDownloadError` (`AccessCheckPage` keeps its name).
- [X] T028 [US1] Edit `src/flows/lattes/download.py` `download_lattes_flow`: set `cache_dir` to `cache/lattes_api`, add `purge_old_html`, add `write_lattes_json` (convert step and the `converted lattes:` line), and make `HORIZON_LATTES_PREFETCH=0` only convert the cache. Until the new flow tests pass.
- [X] T029 [US1] Edit `src/flows/lattes/download.py`: add `HORIZON_LATTES_SAMPLE=N` (integer at most 10, ignore invalid values with a warning) capping `plan.to_download` to the first N and logging per CV calls, bytes and seconds (ids and counts only); add a unit test for the cap in `tests/test_download_lattes_flow.py`.
- [X] T030 [US1] Update every location found in T004 that hardcodes `cache/` for Lattes (state bundle, seal/restore scripts, workflow) so the new `cache/lattes_api` directory is saved and restored with the weekly state (specs 022/029); add or adjust a test where such a script is tested; if none needs a change, record that in the task notes.
- [X] T031 [US1] Add `src/scripts/compare_lattes_conversion.py`: local-only verification script that compares converted JSON with an old-format payload field by field for the tier-1/2 keys of contracts/lattes-json.md, printing counts by default and writing nothing under `data/exports` or `data/reports`; add `tests/test_compare_lattes_conversion.py` that runs it on the synthetic fixture only. The script is not run against real data by this task list.
- [X] T032 [US1] Run `.venv/bin/python -m pytest tests/test_lattes_bundle.py tests/test_lattes_api_client.py tests/test_lattes_api_converter.py tests/test_download_lattes_flow.py -q` and confirm all pass (checkpoint: US1 works offline).

**Checkpoint**: phase tests green before moving on.

---

## Phase 4: User Story 2 - A total failure is loud (P1)

- [X] T033 [US2] Write failing tests `tests/test_lattes_total_failure.py` for `is_total_failure(counts)` in `src/core/logic/raw_rotation.py`: attempted>=1 and zero successes (with and without early stop) is True; all reused is False; some failed some succeeded is False; prefetch disabled / zero attempted is False; counts shape from `rotate_lattes_downloads`.
- [X] T034 [US2] Write failing flow tests in `tests/test_lattes_total_failure.py`: when all downloads fail, `download_lattes_flow` raises `LattesTotalFailure` AFTER the JSON files of already stored bundles are written, logs the exact line `Lattes total failure: N attempted, 0 succeeded (failed=.. not_tried=..); later phases use the stored copies`, and the downloads counts line; all-reused and partial-failure runs do not raise.
- [X] T035 [US2] Write failing test that `python app.py lattes_download` (via the CLI entry function in `app.py`, with the downloader faked) exits with status 1 on `LattesTotalFailure` and 0 otherwise, and that the weekly orchestrator phase tuple `("lattes_download", ..., 5400, False, "app")` stays non-critical and outside `_ARCHIVE_GATE` (assert in `tests/test_lattes_total_failure.py`).
- [X] T036 [US2] Implement `is_total_failure(counts)` in `src/core/logic/raw_rotation.py`.
- [X] T037 [US2] Define `LattesTotalFailure` and raise it in `download_lattes_flow` (`src/flows/lattes/download.py`) after step 4 (JSON written) and the counts lines, so the flow ends Failed with the Telegram state handlers still attached; ensure the process exit code is 1 in `app.py` if not already. Until the US2 tests pass.
- [X] T038 [US2] Check `src/flows/` orchestrator / weekly summary code that builds the Telegram "lattes_download" line and the spec 040 Slack "Fases com falha" list: confirm a non-zero `lattes_download` exit is reported as failed without changing the weekly exit code; add a test if there is none, and record any gap.
- [X] T039 [US2] Run `.venv/bin/python -m pytest tests/test_lattes_total_failure.py -q` (checkpoint: total failure is loud).

**Checkpoint**: phase tests green before moving on.

---

## Phase 5: User Story 3 - Existing safeguards keep working (P2)

- [X] T040 [US3] Edit `tests/test_lattes_rotation.py` to use the bundle helper from `tests/lattes_api_fakes.py` instead of the HTML page helper (cache reuse, rotation, manifest); run it and fix `src/flows/lattes/download.py` only if a safeguard regressed.
- [X] T041 [US3] Edit `tests/test_lattes_access_check_retry.py` to use bundles and make the fake downloader raise `AccessCheckPage` (spec 025 second try, pause, workers); run it.
- [X] T042 [US3] Edit `tests/test_lattes_early_stop.py` to use bundles and `LattesDownloadError` failures (spec 024: stop after 5 in a row, `stopped` count, portal stop line); run it.
- [X] T043 [US3] Add tests in `tests/test_download_lattes_flow.py` that an unchanged, already stored bundle is reused (no `FakeSession` call) and that a 429/5xx exhausting attempts counts as one failed CV toward early stop (US3 scenarios 1-3, FR-004, FR-005, FR-012).
- [X] T044 [US3] Run `.venv/bin/python -m pytest tests/test_lattes_rotation.py tests/test_lattes_access_check_retry.py tests/test_lattes_early_stop.py tests/test_download_lattes_flow.py -q` (checkpoint).

**Checkpoint**: phase tests green before moving on.

---

## Phase 6: User Story 4 - One-time reprocessing after the format change (P3)

- [X] T045 [US4] Find the existing rule-version tests (`git grep -n HORIZON_RULE_VERSION tests`) and write a failing test in the matching file asserting `HORIZON_RULE_VERSION == 9` (or the value chosen in the merge-time task T047) and that `_reset_if_rule_version_changed` rebuilds once and not on a second call (SC-005).
- [X] T046 [US4] Edit `src/core/logic/horizon_identity.py`: set `HORIZON_RULE_VERSION = 9` and add the comment line `# 9 (branch 043): Lattes CVs come from the new CNPq API instead of the scriptLattes page scraping, so every content hash changes and some values are corrected (spec 043 research R8); a database written before is rebuilt once.` after the earlier ones. Until the test passes.
- [X] T047 [US4] Merge-time check (do when preparing the merge, not before): run `git fetch origin && git show origin/main:src/core/logic/horizon_identity.py | grep -n HORIZON_RULE_VERSION`. If main has 8 (branch 042 merged) keep 9. If main still has 7, set 8 in this branch (update the test, the comment and the spec 043 mentions of 9) and tell branch 042 to rebase to 9. Record the decision in the PR description. (Done 2026-11-30: PR #117 merged branch 042 into `main`, which has 8, so this branch keeps 9. The rebase on `main` resolved the conflicts in `horizon_identity.py` (both branch comments kept), `tests/test_rule_version_guard.py` (versions 7 and 8 need a reset, 9 does not), `CLAUDE.md` and `.specify/feature.json` (043's).)
- [X] T048 [US4] Edit `tests/test_idempotent_rerun.py` comment (scriptLattes wording) and confirm `.venv/bin/python -m pytest tests/test_idempotent_rerun.py -q` passes (second run skips unchanged documents).

**Checkpoint**: phase tests green before moving on.

---

## Phase 7: Removal of scriptLattes (FR-011)

- [X] T049 Edit `src/flows/lattes/download.py`: delete `patch_script_lattes_runtime`, `_script_lattes_downloader`, `run_script_lattes_real`, `validate_script_lattes_runtime` (Playwright check), `generate_config`, the effective-list file and any leftover `ScriptLattesRuntimeError`; keep Playwright for SigPesq untouched.
- [X] T050 Edit `tests/test_download_lattes_flow.py`: delete the scriptLattes patch tests and the spec 029 stdout test (replaced by the API tests of Phases 3-4); run the file.
- [X] T051 Edit `src/core/logic/lattes_generators.py`: delete `LattesConfigGenerator`, keep `LattesListGenerator`; edit `tests/test_lattes_generators.py` to drop the config generator test; run it.
- [X] T052 Delete `src/core/logic/strategies/script_lattes_mock.py` with `git rm` after confirming `git grep -n script_lattes_mock ScriptLattesMock` has no importer; run the full test collection `.venv/bin/python -m pytest --collect-only -q`.
- [X] T053 Reword comments/docstrings only (no logic) in `src/adapters/sources/lattes_parser.py` ("Lattes JSON shape, contracts/lattes-json.md"), `src/flows/lattes/complete.py`, `src/flows/lattes/complete_projects.py`, `src/flows/lattes/cv_document.py`, `src/scripts/generate_docentes_executive.py`.
- [X] T054 Run `git grep -n "import scriptLattes\|from scriptLattes"` and confirm zero hits; only then remove the `scriptLattes @ git+...@v0.8.0` pin from `requirements.txt` and `pyproject.toml`. Keep Playwright as a direct dependency.
- [X] T055 Run `.venv/bin/python -m pip uninstall -y scriptLattes` in `.venv` (if installed) and `.venv/bin/python -m pytest -q` to prove nothing still needs it.

**Checkpoint**: phase tests green before moving on.

---

## Phase 8: Polish, docs and final verification

- [X] T056 [P] Update `Makefile` help text of `ingest-lattes-download` (replace "via scriptLattes" with the CNPq API wording, keep the variable list) and the `weekly-flows` help if it mentions scriptLattes.
- [X] T057 [P] Update `README.md`, `docs/flows-and-entrypoints.md` and `docs/operations/automation.md` prose: API download, `cache/lattes_api`, `HORIZON_LATTES_API_BASE`, `HORIZON_LATTES_SAMPLE`, total failure exit 1 (non-critical phase). Leave older historical docs untouched.
- [X] T058 [P] Update the scriptLattes comment in `.github/workflows/weekly-etl.yml` (comment only; no behaviour change).
- [X] T059 Run `.venv/bin/python -m black src tests` and `.venv/bin/python -m isort src tests`, then fix anything flagged by `.venv/bin/python -m flake8 src tests`.
- [X] T060 Run `.venv/bin/python -m black --check src tests`, `.venv/bin/python -m isort --check-only src tests` and `.venv/bin/python -m flake8 src tests`; all three must be clean.
- [X] T061 Run the full suite `.venv/bin/python -m pytest -q` with the network guard on; it must pass with no network access (SC-004) and the count must be at least the T002 baseline minus the deliberately deleted tests.
- [X] T062 Verify against specs/043-lattes-new-portal/quickstart.md only the offline steps (unit tests, lint); do not run the steps that call the real API. Confirm `git status` shows no `data/exports/*.zip` staged.

**Checkpoint**: phase tests green before moving on.

---

## Dependencies & Order

Phase 1 -> 2 -> 3 (US1) -> 4 (US2) -> 5 (US3) -> 6 (US4) -> 7 (removal) -> 8 (polish). US2 depends on the US1 flow wiring (T027-T028 download.py edits); US3 reuses the fakes of Phase 2; removal comes after the new path is proven so the suite stays runnable. MVP = Phases 1-4.

## Manual maintainer steps (NOT tasks; they hit the real API or rebuild data)

1. Run the sample measurement: `HORIZON_LATTES_SAMPLE=3 make ingest-lattes-download` (at most 10 CVs); check calls, bytes and seconds per CV in the log against research R2.
2. Run `compare_lattes_conversion` against real old-format payloads (research R10, SC-002) and confirm only documented differences remain.
3. Run one full weekly/`lattes_download` run (about 435 CVs, first run about 3900 calls) and check SC-001 (>= 95% fresh) and SC-006 (<= 11.6 min rotation).
4. Let the first run after merge rebuild the database once (rule version 9), then a second run to confirm 0 reprocessed unchanged documents (SC-005).
5. Do the merge-time rule-version check (see Phase 6) and decide 9 vs 8.
