# Data model: Lattes follow-ups (spec 044)

No table, column or entity is added. Two existing values change how they are
filled.

## 1. Productivity grant text

Field `informacoes_pessoais.bolsa_produtividade` of the scriptLattes-shaped
JSON written by `convert_bundle` (`data/lattes_json/*.json`).

| Source (`estrutura.cvdoc.BOLSA`) | Type | Use |
|---|---|---|
| `codModalidade` | string | `PQ` / `DT` qualify; picks the standard description when `dscModalidade` is empty |
| `dscModalidade` | string | trimmed description; qualifies when it starts with "Produtividade" (after `normalize_text`) |
| `codCategoria` | string | level; omitted when empty |

Value: `Bolsista de {description} do CNPq[ - Nível {category}]`, or `""`.
Rules and cases: contracts/productivity-grant.md.

Readers: `src/scripts/generate_docentes_executive.py` only (verbatim). Not
read by `LattesParser.parse_personal_info`, so not in any source-record
payload, entity or export. A changed value changes the CV's JSON file and so
its document hash: the CV is processed again and writes nothing new.

## 2. Research production identity

Table `research_productions` (`id`, `title`, `year` NOT NULL,
`production_type_id`, …), owned by `research-domain`.

| Rule | Before | After (spec 044) |
|---|---|---|
| Same production | `title` exactly equal, same `year`, same `production_type_id` | `normalize_text(title)` equal and not empty, same `year`, same `production_type_id` |
| Survivor | any (`LIMIT 1`, no order) | lowest `id` |
| Stored title | first copy's text | unchanged: first copy's text |
| Blank title | could match another blank | never matches |

`normalize_text` (`src/core/logic/initiative_identity.py`): NFD, combining
marks removed, every non-alphanumeric character → space, lower case, spaces
collapsed.

## 3. Production author link

Table `production_authors (production_id, researcher_id)`. One row per pair:
the task checks `SELECT 1 … WHERE production_id = :p AND researcher_id = :r`
before inserting. With the new identity, co-authors of a merged production
point to the survivor; one author listing the item twice gets one link.

## 4. Horizon id and alias

`research_production_decision` (unchanged):

- id: `production:h:{hash12(title, year, type_name)}`, `hash12` over
  `normalize_text` of each part;
- rule: `title_year_type`;
- natural key: `normalize_text(title)|normalize_text(year)|normalize_text(type_name)`.

State transition at the rule-version-10 rebuild, per group of copies:

```text
before: production:h:H~aaaaaa, production:h:H~bbbbbb   (same natural key N, colliding)
after : production:h:H                                  (one row, natural key N)
alias : production:h:H~aaaaaa → production:h:H  reason "rebuild"
        production:h:H~bbbbbb → production:h:H  reason "rebuild"
```

Older aliases whose target was a suffixed id are re-pointed to
`production:h:H` with their own reason kept.

`horizon_meta.rule_version`: 9 → 10 (`HORIZON_RULE_VERSION`).
