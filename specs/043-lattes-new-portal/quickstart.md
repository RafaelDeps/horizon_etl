# Quickstart: Lattes downloads from the new CNPq API (spec 043)

Use `.venv/bin/python` (never `uv run`, which deletes `.venv`; see the
handoff). Never commit `data/exports/*.zip`, `cache/` or anything fetched from
the API.

## 1. Offline checks (no network)

```bash
.venv/bin/python -m pytest -q \
  tests/test_lattes_api_converter.py tests/test_lattes_api_client.py \
  tests/test_lattes_bundle.py tests/test_lattes_total_failure.py \
  tests/test_lattes_rotation.py tests/test_lattes_access_check_retry.py \
  tests/test_lattes_early_stop.py tests/test_download_lattes_flow.py \
  tests/test_lattes_parser.py tests/test_ingest_lattes_projects_flow.py
```

The suite must pass with the network off (SC-004). `tests/conftest.py` makes
any `requests` call outside a test's fake session fail.

## 2. No scriptLattes left

```bash
git grep -n "import scriptLattes\|from scriptLattes" -- src tests   # no output
grep -n -i scriptlattes requirements.txt pyproject.toml              # no output
```

## 3. Sample run (≤10 CVs, before the first full run)

```bash
HORIZON_LATTES_SAMPLE=10 make ingest-lattes-download   # first 10 ids needing a download
```

Expected:

- `cache/lattes_api/` holds up to 10 files named `<id16>`;
- the log shows one line per CV with calls=9, bytes and seconds, and
  `downloads lattes: new=10 …`, then `converted lattes: files=10 …`;
- `data/lattes_json/` holds 10 `NN_Name_<id16>.json` files.

Write down the per-CV time. When the mean is above 5 s or any 429 appears,
raise `HORIZON_LATTES_DOWNLOAD_RETRY_SLEEP_S` or lower the workers before the
full run, and record it in the PR.

## 4. Field-by-field verification against the old data (local only)

```bash
make compare-lattes-conversion OLD=<folder with old-format lattes_json files>   # extracted from a zip of before 2026-11-24
```

The script prints counts only, per area: equal, only in the old payload, only in
the new one, and the CVs edited since (reported apart).
**SC-002 holds when `unexplained=0`.** `--show` prints values on the terminal
for debugging. Do not paste them anywhere public.

## 5. Total failure is loud

```bash
HORIZON_LATTES_API_BASE=http://127.0.0.1:9 HORIZON_LATTES_DOWNLOAD_MAX_ATTEMPTS=1 \
HORIZON_LATTES_DOWNLOAD_RETRY_SLEEP_S=0 HORIZON_FULL_REFRESH=1 \
  .venv/bin/python app.py lattes_download; echo "exit=$?"
```

Expected: `exit=1`, the line `Lattes total failure: …`, and `data/lattes_json/`
still filled from the stored bundles. In the weekly, the phase shows ✗ and the
run reports "passou com avisos".

## 6. One-time rebuild, then idempotent

```bash
make weekly-flows          # first run: rule version 9 → database rebuilt once
make weekly-flows          # second run, no CV changes
```

Second run: the Lattes phases report 0 reprocessed unchanged documents
(SC-005).

## Known gaps after this spec

- `bolsa_produtividade` is filled from `BOLSA` (research D17); grants of other
  agencies (FAPES/CNPq, FUNDECT/CNPq) are still missing.
- B1-B4 old artefacts are kept on purpose (research R7). Fixing them needs its
  own spec and rule version.
