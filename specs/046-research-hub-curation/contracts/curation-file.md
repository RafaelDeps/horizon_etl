# Contract: curation file and curation report

**Feature**: `046-research-hub-curation`

This is the contract between research_hub (producer of the file, reader of the
report) and horizon_etl (reader of the file, producer of the report). Every
table row is one test assertion.

## 1. Curation file

Path: `data/curation/horizon_curations.json` (versioned in this repository;
changed only by Pull Request).

```json
{
  "format_version": 1,
  "operations": [
    {
      "op_id": "6f1c2b9e-0d3a-4c55-9a51-2f3c8e7d1a10",
      "op": "set_field",
      "entity_type": "person",
      "horizon_id": "person:lattes:0059221043399777",
      "field": "campus",
      "old_value": "campus:serra",
      "new_value": "campus:vitoria",
      "reason": "Lotado no campus Vitória desde 2024",
      "author": "curador1",
      "created_at": "2026-12-09T14:00:00Z"
    },
    {
      "op_id": "a0b7d4c1-5e2f-4f6a-8b3c-9d1e2f3a4b5c",
      "op": "merge",
      "entity_type": "organization",
      "keep_horizon_id": "organization:universidade-federal-do-espirito-santo-ufes-brasil",
      "merged_horizon_ids": ["organization:ufes"],
      "reason": "Mesma instituição, com e sem nome completo",
      "author": "curador1",
      "created_at": "2026-12-09T14:05:00Z"
    }
  ]
}
```

| Input | Result |
|---|---|
| no file | run as today; report `"file": {"status": "missing"}` |
| `{"format_version": 2, ...}` | no operation applied; `"file": {"status": "rejected", "reason": "unknown format_version 2"}` |
| not JSON | `"file": {"status": "rejected", "reason": "not valid JSON"}` |
| operation without `reason` | `invalid`, `"reason": "missing field: reason"` |
| `set_field` on `person.email` | `invalid`, `"reason": "field not accepted: person.email"` |
| `set_field` campus with `new_value` `"Vitória"` | `invalid`, `"reason": "new_value is not a campus id"` |
| `reason` holding `123.456.789-09` | `invalid`, `"reason": "personal data"`; the value appears nowhere |
| two operations with the same `op_id` | both `invalid`, `"reason": "duplicate op_id"` |
| `merge` of `initiative` | `invalid`, `"reason": "merge not accepted: initiative"` |
| `merge` whose `merged_horizon_ids` holds `keep_horizon_id` | `invalid` |
| `horizon_id` that is an alias of X | applied to X; report `"resolved_horizon_id": X` |
| `horizon_id` retired or unknown | `missing_record` |
| source campus = `old_value` | `applied` |
| source campus = `new_value` | `already_matched` |
| source campus = a third value | `conflict`, exported campus = `new_value`, report `"source_value"` |
| two `set_field` on the same record and field | the later `created_at` wins; the other `superseded` |
| `merge` B into A | export has A, not B; alias `B → A`, reason `merge`; A keeps id A |
| the same `merge` on the next run | `already_matched`; nothing written |
| `merge` B into A, then A into C | final record C; A and B aliases of C |

## 2. Effect on the exports

- A corrected field shows `new_value` wherever the exports show that field of
  that record (top level and nested).
- A corrected name never changes the record's `horizon_id`.
- A merged record is absent from every `*_canonical.json`; every link it had
  is on the kept record, without repeats.
- `horizon_id_aliases_canonical.json` has one alias per merged id, reason
  `merge`, pointing to the kept id.

## 3. Curation report

Path inside `exports_canonical.zip`: `curation_report.json`.

```json
{
  "format_version": 1,
  "generated_at": "2026-12-12T11:02:31Z",
  "file": {"status": "read", "path": "data/curation/horizon_curations.json",
           "operations": 2},
  "counts": {"applied": 1, "already_matched": 0, "conflict": 0,
             "invalid": 0, "missing_record": 0, "superseded": 1},
  "operations": [
    {
      "op_id": "6f1c2b9e-0d3a-4c55-9a51-2f3c8e7d1a10",
      "op": "set_field",
      "entity_type": "person",
      "horizon_id": "person:lattes:0059221043399777",
      "resolved_horizon_id": "person:lattes:0059221043399777",
      "field": "campus",
      "outcome": "applied",
      "reason": null,
      "source_value": "campus:serra"
    }
  ]
}
```

- `file.status`: `read`, `missing` or `rejected` (with `file.reason`).
- Every operation of the file appears once, in file order.
- `reason` is set for `invalid`, `missing_record`, `superseded` and
  `conflict`; `source_value` is set for `set_field` operations (campus as a
  campus id).
- The report never holds a CPF or phone number: a rejected value is not
  copied.
- The weekly log has one line
  `::notice::Curadoria: N aplicadas, N já iguais, N conflitos, N inválidas, N sem registro, N substituídas.`
