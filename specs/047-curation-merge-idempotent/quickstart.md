# Quickstart: validating that curated merges hold

**Feature**: `047-curation-merge-idempotent`

## 1. Tests

```bash
.venv/bin/python -m pytest tests/test_curation_redirect.py tests/test_curation_merge.py tests/test_apply_curation_flow.py tests/test_person_matcher.py tests/test_horizon_id_assigner.py -q
```

## 2. Sample curation file (validation only, never committed to main)

Built from the database of the run under test, with public names only. Pick
real `horizon_id`s from `horizon_ids_canonical.json` and add these merges to
`data/curation/horizon_curations.json`. The 21 operations already in main can
stay, because they include 4 person merges.

1. `merge` of two persons, a name-only one into a Lattes one (for example the
   4 research_hub merges).
2. `merge` of two organizations (with and without the full name, such as
   "Universidade Federal do Espí­rito Santo, UFES, Brasil").
3. `merge` of two research groups with the same group under two names.
4. A chain: a merge into a record that a later merge joins into a third one.

## 3. Local validation (batch rule: run twice, then a rebuild)

Back up `db/horizon.db` and `data/` first. Ask the maintainer before running
the weekly.

1. **Run 1** (incremental weekly with this feature on the current database):
   - `curation_report.json`: every merge is `applied` (new ones) or
     `already_matched` (the ones that already held).
   - The merged ids are absent from the tables and present in
     `horizon_id_aliases_canonical.json` with reason `merge`.
   - The phase logs show `curation redirect: … used=N` with N > 0 for the
     merges that already existed.
2. **Run 2** (same file, unchanged sources):
   - Every merge is `already_matched` (SC-001).
   - The database fingerprint before and after run 2 is equal (SC-002), with
     no new `horizon_merge_log` row and no alias change.
   - None of the merged names exist as records (SC-003).
   - The links of the merged records are on the kept records, with the same
     counts as run 1 (SC-004).
3. **Rebuild** (`make db-reset`, then the weekly, then the weekly again):
   - First rebuild run: merges `applied`. Second: `already_matched`.
   - Entities, horizon_ids and aliases equal those of run 2 (SC-005).
4. **Removed merge**: remove one person merge from the file and run again.
   - The record exists again with its old horizon_id, and that id is no
     longer an alias (FR-008).
   - Restore the file afterwards.
5. **Privacy**: no CPF or phone pattern in the logs and the report (SC-007).

## 4. Fork validation

Two weekly runs on `047-curation-merge-idempotent` in the RafaelDeps fork,
with the same checks as section 3, steps 1–2. Slack is skipped on the branch.
Nothing goes to the org repository until the maintainer validates it.
