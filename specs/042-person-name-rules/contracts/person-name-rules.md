# Contract: Person name rules (branch 042)

**Feature**: `042-person-name-rules`

Every table below is a test table: each row is one assertion. The rows of
`specs/041-dashboard-visible-fixes/contracts/dashboard-fixes.md`, sections 1
to 3, keep their result.

## 1. `advisor_name(description, co=False) -> Optional[str]`: honorifics (G1)

`src/core/logic/person_name_rules.py`.

| Description | `co=False` | `co=True` |
|---|---|---|
| `Coorientador: Dr.ª Andréa Pontes Viana.` | `None` | `Andréa Pontes Viana` |
| `Orientador: Prof.ª Maria Souza.` | `Maria Souza` | `None` |
| `Orientador: Dr.a Maria Souza.` | `Maria Souza` | `None` |
| `Orientador: Dr.ªMaria Souza.` (no space) | `Maria Souza` | `None` |
| `Orientador: Dr. ª Maria Souza.` | `Maria Souza` | `None` |
| `Orientador: Prof. Dr.º Hélio Rosetti Júnior.` | `Hélio Rosetti Júnior` | `None` |
| `Orientador: Prof.º Drº Cherlio Scandian.` | `Cherlio Scandian` | `None` |
| `Orientador: Dr. José Souza.` / `Drª` / `Dra` / `Prof.` (041 forms) | the name, unchanged | `None` |
| `Orientador: Dr.Ana Souza.` | `Ana Souza` | `None` |
| `Orientador: Dr. A. Souza.` (initial kept) | `A. Souza` | `None` |
| `Orientador: Drumond Silva.` / `Profeta Lima.` / `Draghi Lima.` | the name, unchanged | `None` |

## 2. `is_no_advisor(name) -> bool` and `advisor_name` (G2)

`is_no_advisor` takes an extracted value (no label). `advisor_name` returns
`None` when it is true.

| Description | `advisor_name(…)` |
|---|---|
| `Orientador: Não aplica.` | `None` |
| `Título: não houve. Orientador: não consta.` | `None` |
| `Título: Não exigida. Orientador: Não exigido.` | `None` |
| `Título: NÃO TEVE.. Orientador: NÃO EXISTE..` | `None` |
| `Orientador: Não se aplica..` | `None` |
| `Título: Não se Aplicou. Orientador: Não se Aplicou.` | `None` |
| `Orientador: Não Houve Orientador.` | `None` |
| `Orientador: Nao houve necessidade de monografia.` | `None` |
| `Orientador: NAO HOUVE.` (unaccented, all upper case) | `None` |
| `Orientador: Sem orientador.` / `sem orientador` | `None` |
| `Orientador: Nenhum.` / `Inexistente.` / `N/A.` / `-.` | `None` |
| `Coorientador: Não Definido.` (041 row, `co=True`) | `None` |
| `Orientador: Naomi Souza.` | `Naomi Souza` |
| `Orientador: Nao Nguyen.` (given name "Nao", capital next word) | `Nao Nguyen` |
| `Orientador: Maria da Silva e Souza.` (connectors) | `Maria da Silva e Souza` |
| `Orientador: Curso sem orientador.` (not an exact value; TD-063) | `Curso sem orientador` |

| `is_no_advisor` input | Result |
|---|---|
| `Não houve`, `NÃO EXISTE`, `não consta`, `nÃo sei` | True |
| `Nao houve necessidade`, `NAO HOUVE` | True |
| `Nao Nguyen`, `Naomi Souza`, `Nao` | False |
| `sem orientador`, `SEM ORIENTADOR`, `Inexistente`, `n/a`, `N/A`, `-`, `Nenhum`, `Não há`, `nao definida` | True |
| `Ana Não` (word not at the start) | False |

## 3. `is_role_label(text) -> bool` (G3, FR-004, FR-005)

Whole value, after collapsing spaces, stripping `" -–."` at both ends,
ignoring case and accents.

| Input | Result |
|---|---|
| `- Integrante`, `- Coordenador` | True |
| `coordenador`, `Coordenadora`, `INTEGRANTE`, `Bolsista`, `estudante`, `Colaborador`, `colaboradora`, `Pesquisador`, `PESQUISADORA` | True |
| `- Estudante.`, `  bolsista  ` | True |
| `João Integrante`, `Coordenador do projeto`, `Pesquisador(a)` | False |
| `None`, `""` | False (these are fragments, section 1 of the 041 contract) |
| every row of `NAMES` in `tests/test_person_name_rules.py` | False |

| Description | `advisor_name(…)` |
|---|---|
| `Orientador: Coordenador.` / `Orientador: - Integrante.` | `None` |
| `Orientador: João Integrante.` | `João Integrante` |

## 4. Lattes project members

`LattesProjectMappingStrategy.map_row`
(`src/core/logic/strategies/lattes_projects.py`).

| `raw_members` entry | Result |
|---|---|
| `{"nome": "- Integrante", "papel": "Integrante"}` | skipped (in no name list) |
| `{"nome": "- Coordenador", "papel": "Integrante"}` | skipped |
| `{"nome": "Bolsista", "papel": "Bolsista"}` | skipped |
| `{"nome": "João Integrante", "papel": "Integrante"}` | kept as a researcher |
| `{"nome": "D", "papel": "Integrante"}` (041 row) | skipped |

## 5. Rule version

| Recorded `horizon_meta.rule_version` | `rule_version_requires_reset` |
|---|---|
| `7` | True |
| `8` | False |

`HORIZON_RULE_VERSION == 8`. After one rebuild a second weekly run does not
reset and writes nothing for unchanged sources.

## 6. Unchanged

- `START_TITLE`, `head_before_work_title`, `is_initial`, `is_name_fragment`
  and `_FRAGMENT_WORDS` keep their behaviour; every row of the 041 contract
  sections 1 to 3 and of `tests/test_student_name_rules.py` passes unchanged.
- `src/flows/lattes/projects.py` (lines 686 and 696) is unchanged: it calls
  `advisor_name` and creates nobody when the result is `None`.
- Swapped title and advisor fields (G4, person 8932): no rule; TD-062.
