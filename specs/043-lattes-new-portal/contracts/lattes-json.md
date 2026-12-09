# Contract: Lattes CV JSON read by the downstream flows (spec 043)

`data/lattes_json/{index:02d}_{Sanitized-Name}_{id16}.json`, written by the
`lattes_download` phase from `cache/lattes_api/<id16>` (data-model.md §2).

This contract lists **every key a reader reads**. FR-002 requires these keys
to be present with values equal to what scriptLattes v0.8.0 wrote, except for
the intentional differences D1-D13 of research.md. Keys outside this list may
be left out.

## Tier 1: ingestion readers (must be equal)

| Key path | Readers |
|----------|---------|
| `informacoes_pessoais.{nome_completo, texto_resumo, id_lattes, nome_citacoes, url, atualizacao_cv}` | `LattesParser.parse_personal_info`, `cv_document.read_cv`, `field_merge.lattes_document_date`, `projects.py`, `advisorships.py` |
| `formacao_academica[].{tipo, nome_instituicao, ano_inicio, ano_conclusao, descricao}` | `parse_academic_education`, `person_name_rules.advisor_name` (`descricao`) |
| `projetos_{pesquisa,extensao,desenvolvimento}[].{nome, ano_inicio, ano_conclusao, descricao, integrantes[].{nome,papel}, financiadores[].nome}` | `_parse_generic_projects`, `LattesProjectMappingStrategy` |
| `producao_bibliografica.artigos_periodicos[].{titulo, ano, revista, volume, paginas, doi, autores}` | `parse_articles` |
| `producao_bibliografica.trabalhos_completos_congressos[].{titulo, ano, evento, paginas, autores}` | `parse_conference_papers` |
| `producao_tecnica.<category>[].{titulo, ano, autores, instituicao}`, `patentes_registros.<category>[]` (same keys) | `parse_technical_productions` |
| `premios_titulos[].{descricao, ano}` | `parse_awards` |
| `idiomas[].{nome, compreende, fala, le, escreve}` | `parse_languages` |
| `atuacao_profissional[].{instituicao, periodo, ano_inicio, ano_fim, vinculo, enquadramento, regime, cargo_funcao, tipo}` | `parse_professional_activities` |
| `orientacoes.{concluidas,em_andamento}.<bucket>[].{titulo, orientando, ano_inicio, ano_conclusao, instituicao, tipo_trabalho}` | `parse_advisorships` / `_parse_items` |

Value types follow scriptLattes: years are **strings** (`"2014"`, `""`,
`"Atual"`). `descricao` of projects is a **list** of one string.
`orientacoes` buckets are always present (`[]`).

## Tier 2: report scripts (present, best effort)

| Key path | Readers |
|----------|---------|
| `producao_bibliografica.{livros_publicados, capitulos_livros}[]` | `generate_docentes_executive` |
| `areas_de_atuacao[].{grande_area, area, subarea, especialidade}` | `generate_docentes_executive`, `analyze_venues` |
| `bancas.<bucket>[]` | `generate_docentes_executive`, `generate_mestrado_report` |
| `estatisticas.*` | `generate_docentes_executive` |
| `projetos_pesquisa[].integrantes`, `producao_bibliografica.*.autores` | `analyze_network` |
| `informacoes_pessoais.bolsa_produtividade` | `generate_docentes_executive`: filled from `BOLSA` (D17), `""` when no productivity grant |

## File set invariants

- One file per id in `lattes.list` whose bundle is in `cache/lattes_api/`.
  A listed id with no bundle has no file, and `finish_lattes_listing` reports
  it as a failed download (spec 021, unchanged).
- `clean_lattes_json_output` still empties the folder before writing (as today).
- A bundle that fails `is_curriculum_bundle`, or whose conversion raises, is
  logged by id and gets no file. It never gets a file with empty lists.
