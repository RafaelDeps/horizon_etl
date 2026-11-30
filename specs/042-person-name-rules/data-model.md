# Data Model: Person name rules (non-names stored as people)

**Feature**: `042-person-name-rules` | **Date**: 2026-11-26

No table, column or export field is added or removed. This file lists what
the rules read and which rows change after the rebuild.

## Source texts (read)

| Text | Where it comes from | Rule |
|---|---|---|
| Degree description, `formacao_academica[].descricao` (payload `description`) | Lattes curriculum | `advisor_name` (titles with an ordinal, R2; "no advisor" values, R3; role labels, R4) |
| Project member, `projetos_*[].integrantes[].nome` (payload `raw_members[].nome`) | Lattes curriculum | skipped when `is_name_fragment` or `is_role_label` (R4) |
| Advisorship student | Lattes curriculum | unchanged (R5) |

## Rule objects

All in `src/core/logic/person_name_rules.py`, pure functions of the text.

| Name | Kind | Meaning |
|---|---|---|
| `_ORDINAL` | regex fragment, private | Ordinal after a title: `[aª]`, `.ª`, `. ª`, `º`, `.º`, or `.a` with a lower-case "a" followed by `.`, space, `:` or the end |
| `_ADVISOR_TITLE` | regex, private, changed | `professor`, `prof` and `dr` take `_ORDINAL`; other alternatives unchanged |
| `_drop_titles` | function, private, changed | also strips leading `ª` and `º` |
| `_NO_ADVISOR` | set, private (was `_NOT_DEFINED`) | `nao definido`, `nao definida`, `nao ha`, `nenhum`, `sem orientador`, `inexistente`, `n/a`, `-` |
| `is_no_advisor(name)` | function, **new, public** | True for an accented "Não " start, an unaccented "Nao " start followed by a lower-case word or in an all-upper value, or a `_NO_ADVISOR` value |
| `ROLE_LABELS` | frozenset, **new, public** | `coordenador`, `coordenadora`, `integrante`, `bolsista`, `estudante`, `colaborador`, `colaboradora`, `pesquisador`, `pesquisadora` |
| `is_role_label(text)` | function, **new, public** | True when the whole value, edges `" -–."` stripped, plain, is in `ROLE_LABELS` |
| `advisor_name(description, co)` | function, changed | returns `None` also when `is_role_label` or `is_no_advisor` |
| `START_TITLE`, `is_name_fragment`, `is_initial`, `head_before_work_title` | unchanged | R5 |

Constant in `src/core/logic/horizon_identity.py`: `HORIZON_RULE_VERSION`
7 -> 8.

## Stored rows (after the rebuild under version 8)

| Row | Change |
|---|---|
| `persons` | 15 fewer: 10 "no advisor" statements, 2 role labels, 3 ordinal duplicates (research R6) |
| `academic_educations.advisor_id` / `co_advisor_id` | 18 links empty (statements); 3 links point to the real person (11924, 3429, 8651) |
| `team_members` | the 5 links to "- Coordenador" / "- Integrante" are not created |
| identity index (`horizon_ids`, natural keys `nao houve`, `coordenador`, `ª andrea pontes viana`, …) | follows the person: not created |
| `horizon_meta.rule_version` | `8` |

## Exported values

| Export | Change |
|---|---|
| `researchers_canonical.json` | 18,214 -> 18,199 with the same sources |
| `null_researchers_canonical.json` | 753 -> 740 |
| `outside_ifes_canonical.json` | 3,246 -> 3,244 |
| `academic_education[].advisor_name` / `co_advisor_name` | no statement, no ordinal prefix |
| people graphs | the 15 nodes and their edges are gone; the 3 real persons keep or gain the edges |
| `horizon_id_aliases_canonical.json`, history | 12 ids retired; 3 aliases or retired (R7) |
| everything else | same shape and values |

## States and invariants

- **Database written under rule version 7**: the weekly guard resets it once
  before ingestion; every curriculum is processed under version 8.
- **Database under version 8**: no reset. A second run over unchanged
  sources writes nothing (fixpoint, FR-010).
- **Invariant**: `advisor_name(d)` is never a fragment, a role label or a
  "no advisor" value; every result of the 041 contract is unchanged.
