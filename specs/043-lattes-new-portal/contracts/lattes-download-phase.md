# Contract: the `lattes_download` phase (spec 043)

Entry points: `make ingest-lattes-download`, `python app.py lattes_download`,
and the weekly orchestrator phase `("lattes_download", …, 5400, False, "app")`
(unchanged: non-critical, not in `_ARCHIVE_GATE`).

## Steps

1. Read `data/lattes_run/lattes.list` (or build it from the DB as today).
   No valid id → `ValueError` (unchanged).
2. If `HORIZON_LATTES_PREFETCH` is on: `rotate_lattes_downloads(ids,
   "cache/lattes_api", manifest, share, full, max_workers=…)`. The downloader
   is the API client (contracts/lattes-api.md). Specs 023 (rotation), 024
   (early stop), 025 (second try of access-check CVs) apply unchanged.
3. For each stored bundle: delete the old `cache/<id16>` HTML if present (R5).
4. Empty `data/lattes_json/`, then convert every listed id that has a valid
   bundle (`is_curriculum_bundle`) into its JSON file. A conversion error on one
   CV is logged with the id and skips that CV only.
5. Log the spec 023 counts line (unchanged format) and
   `converted lattes: files=N skipped=M`.
6. If `is_total_failure(counts)`: raise `LattesTotalFailure`, so the flow ends
   **Failed** and the process exits **1**.

No Playwright check, no scriptLattes config file, no `lattes_effective.list`.

## Exit status

| Situation | Exit | Telegram | Slack (spec 040) |
|-----------|------|----------|------------------|
| ≥1 download succeeded (others may fail) | 0 | ✓ | not listed as failed |
| no download needed (everything reused) | 0 | ✓ | not listed |
| prefetch disabled | 0 | ✓ | not listed |
| ≥1 attempted and 0 succeeded (with or without early stop) | 1 | ✗ `lattes_download`, plus the spec 024 portal stop line when the stop fired | "passou com avisos", "Fases com falha: lattes_download" |
| unexpected exception | 1 | ✗ | as above |

In every case the JSON files of the stored bundles are written before the exit
(step 4 runs before step 6), so `lattes_projects` and `lattes_advisorships`
run on the stored copies. The weekly's own exit code does not change, because
the phase is non-critical.

## Log lines (assertable)

```
downloads lattes: new=0 refreshed=0 reused=0 failed=7 reused_after_failure=0 stopped=428
converted lattes: files=0 skipped=0
Lattes total failure: 7 attempted, 0 succeeded (failed=7 not_tried=428); later phases use the stored copies
```

The logs name ids and counts only. CV content is never logged (spec 029).
