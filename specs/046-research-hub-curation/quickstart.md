# Quickstart: validating the curation as a source of truth

**Feature**: `046-research-hub-curation`

## 1. Tests

```bash
.venv/bin/python -m pytest tests/test_curation_rules.py tests/test_curation_overlay.py tests/test_curation_merge.py tests/test_apply_curation_flow.py tests/test_horizon_id_assigner.py tests/test_weekly_orchestrator.py -q
```

## 2. Sample curation file (validation only, never committed)

Built from the database of the run under test (public names only): pick real
`horizon_id`s from `horizon_ids_canonical.json` and write
`data/curation/horizon_curations.json` with:

1. `set_field` `person.campus` on a researcher, `old_value` = current campus.
2. `set_field` `person.campus` on another researcher whose source campus is a
   third value (forces `conflict`).
3. `set_field` `person.name` on a name-only person (`person:h:…`).
4. `set_field` `initiative.status` and `organization.name`.
5. `merge` of two persons that are the same person (two spellings).
6. `merge` of two organizations (with and without the full name).
7. one operation whose `horizon_id` is an alias (from
   `horizon_id_aliases_canonical.json`).
8. one invalid operation (field not accepted) and one with a fake CPF pattern
   in `reason`.

## 3. Local validation (two runs, batch rule)

Back up `db/horizon.db` and `data/` first. Ask the maintainer before running
the weekly.

1. Run 1 (incremental weekly). Check in the new `exports_canonical.zip`:
   - `curation_report.json` lists the 10 operations with the expected
     outcomes (contract section 1).
   - the curated campus, name, status and organization name appear in every
     place of the export (`researchers`, nested lists, graphs).
   - each merged id is absent from the tables and present in
     `horizon_id_aliases_canonical.json` with reason `merge`; the kept id is
     the one chosen.
   - no CPF or phone pattern in the report or the log.
2. Run 2 (same file, unchanged sources): every `applied` merge becomes
   `already_matched`; the export data equal run 1; no change logs or tracking
   rows caused by the curation.
3. Rebuild (`make db-reset`, then the weekly): the exported data equal
   run 1.

## 4. Fork validation

Two weekly runs on `046-research-hub-curation` in the RafaelDeps fork, with
the sample file committed only on the branch (removed before the merge):
the same checks as section 3; Slack is skipped on the branch.
