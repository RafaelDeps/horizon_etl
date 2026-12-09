# Contract: research production matching (spec 044)

## `_find_production(session, title, year, type_id) -> Optional[int]`

In `src/flows/lattes/projects.py`, next to `_find_article`.

- Returns the id of the stored production with the same
  `normalize_text(title)`, the same `year` and the same `production_type_id`;
  the lowest id when several match; `None` otherwise.
- `normalize_text(title) == ""` (blank, only punctuation or spaces) → `None`
  without a query.
- SQL, column-only (no ORM query, no join):

  ```sql
  SELECT id, title FROM research_productions
  WHERE year = :y AND production_type_id = :pti
  ORDER BY id
  ```

  The title is compared in Python. Works unchanged on SQLite and PostgreSQL.
- No fuzzy, prefix or containment matching.

## `ingest_technical_productions_task(productions, target_researcher, session)`

Per item (`title`, `year`, `production_type`):

1. Get or create the production type (unchanged).
2. `existing_id = _find_production(session, title, year, type_id)` when a
   session exists (replaces the exact `title = :t` query). The comment about
   `lazy="joined"` relationships and the psycopg2/libpq crash stays.
3. When `None`: `create_production(title, year, production_type_id)`.
4. `carry` the production and the link (unchanged).
5. Insert `(production_id, researcher_id)` into `production_authors` only when
   absent (unchanged check), then commit; errors roll back the item and mark
   the run partial (unchanged).

| Given | Then |
|---|---|
| CV A lists "Sistema Exemplo: Versão 2", CV B lists "SISTEMA EXEMPLO - VERSAO 2", same year and type | 1 production (A's id and title), links A and B |
| same title, other year, or other type | 2 productions |
| one CV lists "Processo exemplo" and "Processo Exemplo." | 1 production, 1 link |
| title "..." | never matches; a new production each time |
| several stored rows already match | the lowest id |
| item ingested twice for the same author (rerun) | nothing written the second time |

## Rule version and ids

- `HORIZON_RULE_VERSION = 10`, comment `10 (branch 044)`.
- `research_production_decision` unchanged (already `normalize_text` on
  title, year and type name).
- Rebuild once; old `production:h:H~xxxxxx` ids become `rebuild` aliases of
  `production:h:H`; older production aliases re-pointed.
- Guard: a database at version 9 is reset once; at version 10 it is kept.
