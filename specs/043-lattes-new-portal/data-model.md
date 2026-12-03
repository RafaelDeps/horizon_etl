# Data model: Lattes downloads after the CNPq portal change (spec 043)

No database table or domain entity changes. The models below are files that
the Lattes download phase writes and reads, and the in-memory results it
counts.

## 1. Lattes API bundle (raw cache item)

Path: `cache/lattes_api/<id16>`, a UTF-8 JSON file with no extension. It is
written only when all 9 requests of research R1 succeeded. It goes to a
temporary file in the same folder first and is then moved into place with
`os.replace`.

| Field | Type | Rule |
|-------|------|------|
| `format` | str | always `"horizon-lattes-api/1"`. Any other value means "not a curriculum" (R4). |
| `lattes_id` | str | 16 digits; equals the file name |
| `downloaded_at` | str | ISO-8601 UTC of the last successful request |
| `source` | str | the API base URL used |
| `estrutura` | object | the parsed JSON of `/cv/<id>/estrutura`. `cvdoc` is kept as the original JSON **string** (byte-faithful raw input). |
| `sections` | object | key = section name from R1 (`formacao`, `atuacoes`, `producoes`, `orientacoes`, `premios-titulos`, `idiomas`, `areas-atuacao`, `bancas`); value = the response body text (XML), or `""` for 204/empty |
| `status` | object | key = section name; value = HTTP status (200 or 204), for diagnostics |

Validation (`is_curriculum_bundle`, R4): `format` matches; `lattes_id`
matches; `json.loads(estrutura.cvdoc)` has `NUMERO-IDENTIFICADOR == lattes_id`
and a non-empty `DADOS-GERAIS.NOME-COMPLETO`; all 8 section keys are present;
no section text starts with `<!doctype html` or `<html`; at least one section
is not empty.

Lifecycle (per CV id, specs 023/024/025 unchanged):

```
missing ──download ok──▶ stored(date in manifest) ──rotation picks it──▶ refreshing
   ▲                          ▲                                            │
   │                          └────────── refresh ok (os.replace) ─────────┤
   └── download failed / access check (nothing written)                    │
                              stored (kept) ◀── refresh failed ────────────┘
```

Transition from the HTML cache: after `cache/lattes_api/<id>` is stored,
`cache/<id>` (old scriptLattes HTML), if present, is deleted (R5).

## 2. Converted CV JSON (reader contract)

Path: `data/lattes_json/{index:02d}_{Sanitized-Name}_{id16}.json`, where
`index` is the 0-based line of the id in `lattes.list` and the name is
sanitized as scriptLattes did (R6). The shape is the scriptLattes v0.8.0 shape,
limited to the keys in contracts/lattes-json.md. All text goes through the
text rules of R6 (unescape until stable, collapse whitespace, map C1
characters through cp1252).

Notation: `A@E` = attribute `A` of element `E`. Element lookup is by tag
anywhere under the section root (`iter`), never by fixed path.

### 2.1 `informacoes_pessoais` (from `estrutura.cvdoc`)

| Key | Source | Rule |
|-----|--------|------|
| `id_lattes` | `NUMERO-IDENTIFICADOR` | |
| `nome_completo` | `DADOS-GERAIS.NOME-COMPLETO` | |
| `nome_citacoes` | `DADOS-GERAIS.NOME-EM-CITACOES-BIBLIOGRAFICAS` | as given (`;`-separated) |
| `atualizacao_cv` | `DATA-ATUALIZACAO` | `ddmmyyyy` → `dd/mm/yyyy`; `""` when not 8 digits |
| `url` | id | `http://lattes.cnpq.br/<id16>` |
| `texto_resumo` | `DADOS-GERAIS.RESUMO-CV.TEXTO-RESUMO-CV-RH` | + `" (Texto informado pelo autor)"` when not empty, else `""` |
| `bolsa_produtividade` | `estrutura.cvdoc.BOLSA` | `Bolsista de {description} do CNPq[ - Nível {category}]` for PQ/DT/"Produtividade..." grants, else `""` (D17) |
| `sexo`, `rotulo`, `periodo`, `endereco_profissional` | n/a | `""` (D8, R12) |

### 2.2 `formacao_academica[]` (section `formacao`)

One item per child of `FORMACAO-ACADEMICA-TITULACAO`, in document order,
except `POS-DOUTORADO` and `LIVRE-DOCENCIA`.

Institution label (shared by 2.2 and 2.4): `name, SIGLA, País`, where `SIGLA`
= `SIGLA-INSTITUICAO@INFORMACAO-ADICIONAL-INSTITUICAO` and `País` =
`NOME-PAIS-INSTITUICAO@…`, looked up by `CODIGO-INSTITUICAO` in the
`INFORMACOES-ADICIONAIS-INSTITUICOES` block of `formacao`. Empty parts are left
out.

Degree label by tag (from the 13 labels in the reference payloads):

| Tag | Label | Feminine/masculine for "interrompid…" |
|-----|-------|----------------------------------------|
| `ENSINO-FUNDAMENTAL-PRIMEIRO-GRAU` | `Ensino Fundamental (1º grau)` | o |
| `ENSINO-MEDIO-SEGUNDO-GRAU` | `Ensino Médio (2º grau)` | o |
| `CURSO-TECNICO-PROFISSIONALIZANTE` | `Curso técnico/profissionalizante` | o |
| `GRADUACAO` | `Graduação` | a |
| `APERFEICOAMENTO` | `Aperfeiçoamento` | o |
| `ESPECIALIZACAO` | `Especialização` | a |
| `RESIDENCIA-MEDICA` | `Especialização - Residência médica` | a |
| `MESTRADO` | `Mestrado` | o |
| `MESTRADO-PROFISSIONALIZANTE` | `Mestrado profissional` | o |
| `DOUTORADO` | `Doutorado` | o |

| Key | Rule |
|-----|------|
| `tipo` | `STATUS-DO-CURSO`: `CONCLUIDO` → `"{label} em {NOME-CURSO}"`; `EM_ANDAMENTO` → `"{label} em andamento em {NOME-CURSO}"`; `INCOMPLETO` → `"{label} interrompid{a/o} em {ANO-DE-CONCLUSAO} em {NOME-CURSO}"` (B3). With no course: `"{label}"` (plus the status words). |
| `nome_instituicao` | institution label of `NOME-INSTITUICAO`/`CODIGO-INSTITUICAO` |
| `ano_inicio` | `ANO-DE-INICIO` (str, `""` when absent) |
| `ano_conclusao` | `ANO-DE-CONCLUSAO` (str, `""` when absent or in progress) |
| `descricao` | parts joined by `" "`, each present only when its value is not empty: `"Título: {T}[, Ano de obtenção: {ANO-DE-OBTENCAO-DO-TITULO}]."` where `T` = `TITULO-DA-DISSERTACAO-TESE` or `TITULO-DO-TRABALHO-DE-CONCLUSAO-DE-CURSO` or `TITULO-DA-MONOGRAFIA`; `"Orientador: {NOME-COMPLETO-DO-ORIENTADOR or NOME-DO-ORIENTADOR}."`; `"Coorientador: {NOME-DO-CO-ORIENTADOR}."`; `"Bolsista do(a): {NOME-AGENCIA}."` when `FLAG-BOLSA=SIM`. |

The advisor value is written verbatim, so the person-name rules
(`advisor_name`, specs 041/042) decide whether it is a person (FR-006).

### 2.3 `projetos_pesquisa[]`, `projetos_extensao[]`, `projetos_desenvolvimento[]` (section `atuacoes`)

One item per `PROJETO-DE-PESQUISA`, grouped by `NATUREZA`: `PESQUISA`,
`EXTENSAO`, `DESENVOLVIMENTO`. Other natures (`OUTRA`) are dropped. A project
listed again, in the same or another `ATUACAO-PROFISSIONAL` block, is written
once. Two items are the same project when their `NOME-DO-PROJETO` (whitespace
collapsed, case ignored) and `ANO-INICIO` match. `SEQUENCIA-PROJETO` is not a
key: in real curricula one number is reused for different projects, and one
project appears under several numbers.

| Key | Rule |
|-----|------|
| `nome` | `NOME-DO-PROJETO` (or `None` when empty, as `nv()` did) |
| `ano_inicio` | `ANO-INICIO` or `None` |
| `ano_conclusao` | `ANO-FIM`, or `"Atual"` when empty |
| `descricao` | `["Descrição: {DESCRICAO-DO-PROJETO}"]` (list of one string; `None` when the description is empty) |
| `tipo` | `Projeto de pesquisa` / `Projeto de extensão` / `Projeto de desenvolvimento` |
| `integrantes` | `[{nome: NOME-COMPLETO, papel: "Coordenador" if FLAG-RESPONSAVEL=SIM else "Integrante"}]` over `INTEGRANTES-DO-PROJETO` in `ORDEM-DE-INTEGRACAO`; key left out when empty |
| `financiadores` | `[{nome: NOME-INSTITUICAO, tipo_apoio: label(NATUREZA)}]` over `FINANCIADOR-DO-PROJETO` with a non-empty name; labels `BOLSA`→`Bolsa`, `AUXILIO_FINANCEIRO`→`Auxílio financeiro`, `REMUNERACAO`→`Remuneração`, `COOPERACAO`→`Cooperação`, `OUTRO`/`OUTRA`→`Outra`; key left out when empty |

### 2.4 `atuacao_profissional[]` (section `atuacoes`)

One item per `VINCULOS` of each `ATUACAO-PROFISSIONAL` (the table below), then
one item per dated activity of that institution (D15): every child of an
`ATIVIDADES-DE-*` or `OUTRAS-ATIVIDADES-TECNICO-CIENTIFICA` group except
`PARTICIPACAO-EM-PROJETO` (`ENSINO`, `DIRECAO-E-ADMINISTRACAO`,
`CONSELHO-COMISSAO-E-CONSULTORIA`, `PESQUISA-E-DESENVOLVIMENTO`, `ESTAGIO`,
`SERVICO-TECNICO-ESPECIALIZADO`, `EXTENSAO-UNIVERSITARIA`,
`TREINAMENTO-MINISTRADO`, `OUTRA-ATIVIDADE-TECNICO-CIENTIFICA`). An activity
item has the same institution keys, `periodo` = `"{MM/YYYY or YYYY} - {MM/YYYY,
YYYY or 'Atual'}"` from `MES-INICIO`/`ANO-INICIO`/`MES-FIM`/`ANO-FIM`,
`ano_inicio`, `ano_fim` (`"Atual"` when empty), and `None` for `vinculo`,
`enquadramento`, `regime` and `cargo_funcao`. Identical items (two courses in
one period) are returned once by the parser, as scriptLattes did.

A bond whose `OUTRO-VINCULO-INFORMADO` is one of the four labels the Lattes
form writes for reviewing and editorial roles (`Revisor de periódico`,
`Revisor de projeto de fomento`, `Membro de comitê assessor`, `Membro de corpo
editorial`; whitespace collapsed, case ignored) is not an item (D16). Other
free-text bonds stay.

Bond items:

| Key | Rule |
|-----|------|
| `instituicao` | institution label of `NOME-INSTITUICAO@ATUACAO-PROFISSIONAL` (acronym and country only when `formacao` lists the institution; D13) |
| `instituicao_nome`, `instituicao_sigla`, `instituicao_pais` | the three parts, or `None` |
| `periodo` | `"{ANO-INICIO} - {ANO-FIM or 'Atual'}"` |
| `ano_inicio` | `ANO-INICIO` or `None` |
| `ano_fim` | `ANO-FIM`, or `"Atual"` when empty |
| `vinculo` | `OUTRO-VINCULO-INFORMADO` when `TIPO-DE-VINCULO` is `LIVRE`/`OUTRO`, else label: `SERVIDOR_PUBLICO`→`Servidor Público`, `CELETISTA`→`Celetista`, `COLABORADOR`→`Colaborador`, `BOLSISTA`→`Bolsista`, `PROFESSOR_VISITANTE`→`Professor Visitante`, others → the enum with `_`→space, first letter upper |
| `enquadramento` | `OUTRO-ENQUADRAMENTO-FUNCIONAL-INFORMADO` when `ENQUADRAMENTO-FUNCIONAL` is `LIVRE`/`OUTRO`, else the enum with `_`→space, first letter upper (`PROFESSOR_TITULAR`→`Professor titular`) |
| `regime` | `"Dedicação exclusiva"` when `FLAG-DEDICACAO-EXCLUSIVA=SIM`, else `None` |
| `cargo_funcao` | `None` |
| `tipo` | `"Atuação profissional"` |

### 2.5 Production (section `producoes`)

`producao_bibliografica`:

| Key | Element | Item keys |
|-----|---------|-----------|
| `artigos_periodicos` | `ARTIGO-PUBLICADO` | `titulo` ← `TITULO-DO-ARTIGO`; `ano` ← `ANO-DO-ARTIGO`; `revista` ← `TITULO-DO-PERIODICO-OU-REVISTA`; `volume`; `numero` ← `FASCICULO`; `paginas` ← `"{PAGINA-INICIAL}-{PAGINA-FINAL}"` (empty parts left out); `issn`; `doi` ← `"http://dx.doi.org/" + DOI` or `""`; `autores`; `qualis` `""` |
| `trabalhos_completos_congressos` | `TRABALHO-EM-EVENTOS` with `NATUREZA=COMPLETO` | `titulo` ← `TITULO-DO-TRABALHO`; `ano` ← `ANO-DO-TRABALHO`; `evento` ← `NOME-DO-EVENTO`; `cidade` ← `CIDADE-DO-EVENTO`; `paginas`; `isbn`; `autores` |
| `livros_publicados` | `LIVRO-PUBLICADO-OU-ORGANIZADO` | `titulo`, `ano`, `autores`, `editora` ← `NOME-DA-EDITORA`, `cidade` ← `CIDADE-DA-EDITORA`, `isbn`, `paginas` ← `NUMERO-DE-PAGINAS` |
| `capitulos_livros` | `CAPITULO-DE-LIVRO-PUBLICADO` | `titulo` ← `TITULO-DO-CAPITULO-DO-LIVRO`, `ano`, `autores`, `titulo_livro` ← `TITULO-DO-LIVRO`, `editora`, `cidade`, `isbn`, `paginas` |

`autores` = `NOME-PARA-CITACAO@AUTORES` sorted by `ORDEM-DE-AUTORIA`, joined
with `" ; "`.

`producao_tecnica` (category key = `production_type` stored by
`parse_technical_productions`); every item has `titulo`, `ano`, `autores`,
plus the listed keys:

| Category | Elements | Extra keys |
|----------|----------|------------|
| `softwares_sem_patente` | `SOFTWARE` without `REGISTRO-OU-PATENTE` | `instituicao` ← `INSTITUICAO-FINANCIADORA`, `finalidade` |
| `produtos_tecnologicos` | `PRODUTO-TECNOLOGICO` | `tipo` ← `TIPO-PRODUTO`, `finalidade` |
| `processos_tecnicas` | `PROCESSOS-OU-TECNICAS` | `tipo` ← `NATUREZA` |
| `trabalhos_tecnicos` | `TRABALHO-TECNICO` | `tipo` ← `NATUREZA` |
| `outras_producoes_tecnicas` | children of `DEMAIS-TIPOS-DE-PRODUCAO-TECNICA` except `APRESENTACAO-DE-TRABALHO`, `PROGRAMA-DE-RADIO-OU-TV` and `ORGANIZACAO-DE-EVENTO` | `tipo` ← `NATUREZA` or the element name |
| `entrevistas` | `PROGRAMA-DE-RADIO-OU-TV` | `veiculo` ← `EMISSORA` |
| `softwares_com_patente` | n/a | always `[]` (scriptLattes never filled it; reference count 0) |

`patentes_registros` (D12, new data):

| Category | Elements |
|----------|----------|
| `programas_computador` | `SOFTWARE` with `REGISTRO-OU-PATENTE` (`numero_registro` ← `CODIGO-DO-REGISTRO-OU-PATENTE`, `instituicao` ← `INSTITUICAO-DEPOSITO-REGISTRO`) |
| `patentes` | `PATENTE` (same keys plus `data` ← `DATA-PEDIDO-DE-DEPOSITO`) |
| `desenhos_industriais` | `DESENHO-INDUSTRIAL` |

Title attribute: the first non-English `TITULO-…` attribute of the
`DADOS-BASICOS-…` child. Year: `ANO` / `ANO-DO-…` of the same child.

### 2.6 `orientacoes` (section `orientacoes`)

`{"concluidas": {bucket: [...]}, "em_andamento": {bucket: [...]}}` with all
seven buckets always present (`[]` when empty).

| Element (concluded / in progress) | Bucket | `tipo_trabalho` concluded / in progress (B4) |
|-----------------------------------|--------|----------------------------------------------|
| `ORIENTACOES-CONCLUIDAS-PARA-POS-DOUTORADO` / `ORIENTACAO-EM-ANDAMENTO-DE-POS-DOUTORADO` | `pos_doutorado` | `""` / `""` |
| `…-PARA-DOUTORADO` / `…-DE-DOUTORADO` | `doutorado` | `Tese` / `Tese` |
| `…-PARA-MESTRADO` / `…-DE-MESTRADO` | `mestrado` | `Dissertação` / `Dissertação` |
| `OUTRAS-…` with `NATUREZA` `MONOGRAFIA_DE_CONCLUSAO_DE_CURSO_APERFEICOAMENTO_E_ESPECIALIZACAO` / `ORIENTACAO-EM-ANDAMENTO-DE-APERFEICOAMENTO-ESPECIALIZACAO` | `especializacao` | `Monografia` / `Monografia` |
| `OUTRAS-…` with `TRABALHO_DE_CONCLUSAO_DE_CURSO_GRADUACAO` / `ORIENTACAO-EM-ANDAMENTO-DE-GRADUACAO` | `tcc` | `Trabalho de Conclusão de Curso` / same |
| `OUTRAS-…` with `INICIACAO_CIENTIFICA` / `ORIENTACAO-EM-ANDAMENTO-DE-INICIACAO-CIENTIFICA` | `iniciacao_cientifica` | `Trabalho de Conclusão de Curso` / `Iniciação Científica` |
| `OUTRAS-…` otherwise (`ORIENTACAO-DE-OUTRA-NATUREZA`, text natures) | `outros` | `Trabalho` / `""` |

In-progress natures come as text (`"Orientação de outra natureza"`). They are
normalized (upper case, spaces → `_`) before matching.

| Item key | Concluded | In progress |
|----------|-----------|-------------|
| `titulo` | `TITULO@DADOS-BASICOS…` | `TITULO-DO-TRABALHO@DADOS-BASICOS…` |
| `orientando` | `NOME-DO-ORIENTADO@DETALHAMENTO…` | `NOME-DO-ORIENTANDO@DETALHAMENTO…` |
| `ano_inicio` | `ANO` | `ANO` |
| `ano_conclusao` | `ANO` (key only on concluded) | n/a |
| `instituicao` | B1: `s = inst + (", " + NOME-DA-AGENCIA if agency)`; `s.rpartition(", ")[0]` when `", "` in `s`, else `s`; `inst` = `NOME-DA-INSTITUICAO` or `NOME-INSTITUICAO` | the same; for the `outros` bucket, B2 prefixes `"{NATUREZA text}. "` |
| `tipo_trabalho` | table above | table above |
| `curso` | `NOME-DO-CURSO` or `NOME-CURSO` | same |

### 2.7 Other lists

| Key | Source | Item |
|-----|--------|------|
| `premios_titulos` | `PREMIO-TITULO` | `descricao` = `"{NOME-DO-PREMIO-OU-TITULO}, {NOME-DA-ENTIDADE-PROMOTORA}."` (without `", …"` when there is no entity); `ano` ← `ANO-DA-PREMIACAO` |
| `idiomas` | `IDIOMA` | `nome` ← `DESCRICAO-DO-IDIOMA`; `compreende/fala/le/escreve` ← `PROFICIENCIA-DE-COMPREENSAO/FALA/LEITURA/ESCRITA` mapped `BEM`→`Bem`, `RAZOAVELMENTE`→`Razoavelmente`, `POUCO`→`Pouco`, else `""` |
| `areas_de_atuacao` | `AREA-DE-ATUACAO` (`areas-atuacao`) | `grande_area` ← `NOME-GRANDE-AREA-DO-CONHECIMENTO` (enum `_`→space, title case: `ENGENHARIAS`→`Engenharias`, `CIENCIAS_EXATAS_E_DA_TERRA`→`Ciências Exatas e da Terra` through a fixed table of the 9 CNPq major areas); `area` ← `NOME-DA-AREA-DO-CONHECIMENTO`; `subarea` ← `NOME-DA-SUB-AREA-DO-CONHECIMENTO`; `especialidade` ← `NOME-DA-ESPECIALIDADE` |
| `bancas` | `PARTICIPACAO-EM-BANCA-*` (`bancas`) | buckets `mestrado`, `doutorado`, `qualificacao_doutorado`, `qualificacao_mestrado`, `graduacao`, `outras` by element (`…-DE-MESTRADO`, `…-DE-DOUTORADO`, `…-DE-EXAME-QUALIFICACAO` split by `NIVEL`/`NATUREZA`, `…-DE-GRADUACAO`, others); item `titulo` ← `TITULO`, `ano` ← `ANO`, `participantes` ← `NOME-COMPLETO-DO-PARTICIPANTE-DA-BANCA` joined `"; "`, `nome_candidato` ← `NOME-DO-CANDIDATO` |
| `estatisticas` | derived | the scriptLattes counts (`total_artigos_periodicos`, …) over the lists above |

## 3. Download outcome (in memory, per run)

Unchanged from specs 023-025 (`download_counts`): `new`, `refreshed`,
`reused`, `failed`, `reused_after_failure`, `stopped`, `retried`,
`recovered`, `failed_ids`, `stopped_ids`, `retried_ids`.

New derived value (R11):

```
attempted = new + refreshed + failed
total_failure = attempted >= 1 and (new + refreshed) == 0
```

Per-CV failure classes (logged with the id only, never CV content):
`AccessCheckPage` (HTML instead of data, spec 025 second try),
`CurriculumUnavailable` (unknown id, bad or empty payload, 4xx),
`LattesDownloadError` (transient failure after the last attempt: 429, 5xx,
timeout, connection).

## 4. Recorded sample (test fixture)

`tests/fixtures/lattes_api/`: synthetic and hand-written (FR-010).

| File | Content |
|------|---------|
| `0000000000000001/estrutura.json` | a `cvdoc` for "Pessoa Exemplo Um", id `0000000000000001`, update date `01022026` |
| `0000000000000001/<section>.xml` | one file per R1 section. Covers: every degree tag and status (including an in-progress degree and an interrupted one), the Oasisbr-free title, an "Orientador: Não se aplica" advisor, projects of each nature including `OUTRA`, a responsible flag, an empty-named financier, a double-escaped `&amp;amp;`, a `&amp;#10;` line break and a `\x93…\x94` pair, an article with DOI and pages, a full and an abstract-only event paper, registered and unregistered software, an advisorship of every bucket concluded and in progress, an institution with an agency (B1), an "other nature" in-progress item (B2), awards with and without entity, two languages, one area, one banca of each kind |
| `0000000000000001/expected.json` | the scriptLattes-shaped JSON written by hand from the rules of §2 |
| `0000000000000002/…` | an empty-sections CV (all 8 sections 204) → `CurriculumUnavailable` |
| `html_access_check.html` | a short page with a `recaptcha` script tag |
| `estrutura_500.json` | the 500 JSON body of an unknown id |

No fixture holds a real name, id or text.
