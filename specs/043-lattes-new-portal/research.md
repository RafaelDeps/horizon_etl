# Research: Lattes downloads after the CNPq portal change (spec 043)

Planning run of 2026-11-26, unattended. Every decision below records its
rationale and the alternatives that were rejected. Measurements and field
comparisons used 3 real CVs, fetched one after another with a 1.5 s pause.
The responses were kept only in the session scratchpad. No real personal data
is quoted here or committed: the examples below are synthetic, or they show
only field names and counts.

Sources of the comparison:

- the new API responses of 3 CVs from `data/lattes_run/lattes.list` (rows 1-3);
- the scriptLattes-era payloads of the same CVs in `source_records_canonical.json`
  of `data/exports/exports_canonical.zip` at commit `2e4d162` (weekly run of
  2026-11-23, Lattes copies up to 4 weeks old because of the spec 023
  rotation), plus the distributions over all 431 CVs in that file;
- the scriptLattes v0.8.0 source in `.venv` (`grupo.py`
  `gerarArquivosJSONIndividuais`, `separar_tipo_instituicao`, the item
  classes): it defines the JSON shape that the readers expect.

---

## R1. API sections and call plan

**Decision**: per CV, 9 GET requests, made one after another inside one worker:

| # | Request | Used for |
|---|---------|----------|
| 1 | `GET {base}/cv/{id16}/estrutura` | identity check, name, citation names, resume, update date |
| 2 | `GET {base}/cv/{id16}/secao.xml?secao=formacao` | `formacao_academica` |
| 3 | `…secao=atuacoes` | `atuacao_profissional`, `projetos_*` |
| 4 | `…secao=producoes` | `producao_bibliografica`, `producao_tecnica`, `patentes_registros` |
| 5 | `…secao=orientacoes` | `orientacoes` (concluded and in progress) |
| 6 | `…secao=premios-titulos` | `premios_titulos` |
| 7 | `…secao=idiomas` | `idiomas` |
| 8 | `…secao=areas-atuacao` | `areas_de_atuacao` (docentes reports) |
| 9 | `…secao=bancas` | `bancas` (docentes and mestrado reports) |

`{base}` = `https://busca-cv-lattes-api.cnpq.br/busca-textual-api/v1/busca-curriculo`.

**Rationale** (what was measured):

- `secao.xml?secao=<name>` returns CNPq's standard Lattes XML for that part of
  the CV. The valid names are the keys of `secoes/has-content` and the names in
  the web app bundle: `formacao, atuacoes, producoes, orientacoes,
  premios-titulos, idiomas, areas-atuacao, bancas, patentes, eventos, inovacao,
  licencas, enderecos, educacao-popularizacao, informacoes-complementares`.
- `producoes` already holds `PRODUCAO-BIBLIOGRAFICA`, `PRODUCAO-TECNICA`
  (with `REGISTRO-OU-PATENTE` and `PATENTE`) and `OUTRA-PRODUCAO`. On all 3
  CVs, `patentes` returned exactly the `PRODUCAO-TECNICA` part of `producoes`
  (same `SEQUENCIA-PRODUCAO` set). So `patentes` is not requested.
- `orientacoes` holds both `ORIENTACOES-CONCLUIDAS` and
  `ORIENTACOES-EM-ANDAMENTO`. Concluded ones are also in `producoes`
  (`OUTRA-PRODUCAO/ORIENTACOES-CONCLUIDAS`). They are read only from
  `orientacoes`, so none is counted twice. The root element varies: it is
  `<orientacoes>` with both groups, or `ORIENTACOES-CONCLUIDAS` directly when
  the CV has only concluded ones. The converter therefore looks for elements by
  tag anywhere in the tree, never by fixed path.
- `estrutura` returns JSON whose `cvdoc` (a JSON string) has `DADOS-GERAIS`
  (`NOME-COMPLETO`, `NOME-EM-CITACOES-BIBLIOGRAFICAS`,
  `RESUMO-CV/TEXTO-RESUMO-CV-RH`), `NUMERO-IDENTIFICADOR` and
  `DATA-ATUALIZACAO` (`ddmmyyyy`).
- The JSON endpoints (`orientacoes?idiomaAplicacao=2`,
  `producao/por-sequencias`, which is POST-only and returns HTTP 405 on GET)
  give display-oriented JSON with fewer fields than the XML. They are not used.

**Alternatives rejected**:

- *All ~15 endpoints*: against FR-012, and about 6500 calls per full run.
- *Use `secoes/has-content` to skip empty sections*: rejected, because the
  endpoint is wrong. For one sampled CV it said `orientacoes: false` while the
  section held 48 advisorships. That would silently drop data.
- *Use `cvdoc.SECOES` from `estrutura`*: also incomplete. For one CV it left out
  `PRODUCOES`, which held 100+ items.
- *Drop `areas-atuacao` and `bancas` (7 calls instead of 9)*: rejected. The
  report scripts that run in the weekly docentes block
  (`generate_docentes_executive`, `generate_mestrado_report`, `analyze_venues`)
  read `areas_de_atuacao` and `bancas`. Without them those sections of the
  reports would silently become zero. Two cheap calls (about 0.2-0.3 s each)
  are the smaller cost.

## R2. Timing and rate limits (measurement)

Sequential, one worker, 1.5 s pause between calls, 2026-11-26 15:45 UTC:

| CV | Calls | Bytes (total) | Network time | Notes |
|----|-------|---------------|--------------|-------|
| A (large CV) | 9 | ~750 KB | 3.9 s | largest section 355 KB (`producoes`) |
| B | 9 | ~250 KB | 2.1 s | |
| C | 9 | ~180 KB | 10.6 s | first call of the session took 8.8 s (cold) |

- Per call: median 0.25 s, range 0.04-1.15 s, plus one cold start of 8.8 s.
- Headers: no `X-RateLimit-*`, no `Retry-After`. The only headers seen were
  `Cache-Control: no-cache…`, `X-Frame-Options`, `X-Content-Type-Options` and
  `X-XSS-Protection`. No 429 was seen.
- Error shapes: an unknown id returns **HTTP 500** JSON on `estrutura`
  (`{"status":500,"error":"Internal Server Error",…}`) and **HTTP 204** with an
  empty body on `secao.xml`. An unknown section name also returns **HTTP 204**.
  An empty section of a real CV returns either 204 (empty body) or 200 with an
  empty root element (`<premios-titulos/>`).

**Projection** (9 calls, about 2.5-4 s of network time per CV, 3 workers, no
pause):

- rotation run (spec 023, one quarter, about 110 CVs): about 1.5-2.5 min,
  against 7.7 min before the outage (report 2026-10-29). SC-006 allows up to
  11.6 min.
- first run after the merge (all 435 CVs are new, R5): about 3900 calls,
  roughly 6-10 min, against the 30.2 min cold scriptLattes run (report
  2026-10-29) and the 90 min phase timeout.

**Decision**: keep the spec 024/025 defaults (3 workers, 2 attempts, 30 s
retry sleep, early stop after 5 failures in a row). Add no pause between the
calls of one CV. The quickstart has a ≤10-CV sample step
(`HORIZON_LATTES_SAMPLE`, see contracts) to measure before the first full run,
as the Clarifications ask.

**Alternatives rejected**: a fixed pause per call (1 s would add about 1 h to
the first run with no evidence that it is needed; 429/`Retry-After` handling
covers throttling); more workers (unknown limits, so stay conservative).

## R3. HTTP client and failure classification

**Decision**: a `requests.Session` adapter
(`src/adapters/sources/lattes_api_client.py`) behind a port
(`src/core/ports/lattes_source.py`). Per request: timeout `(10 s connect,
60 s read)`, a browser-like `User-Agent`, `Accept: application/json,
application/xml, */*`. Outcome per request:

| Response | Class | Effect |
|----------|-------|--------|
| 200 with JSON (estrutura) or XML (section) | ok | kept |
| 204, or 200 with an empty root element | empty section | kept as empty (Edge case "some sections empty") |
| 200/any status with `text/html`, or a body starting `<!doctype html`/`<html`, or a body that mentions `recaptcha` | access check | `AccessCheckPage` (spec 025 second try) |
| 429, 5xx, timeout, connection error | transient | failed attempt; wait `Retry-After` (seconds or HTTP date, capped at 300 s) or the retry sleep, whichever is longer; then try again up to `HORIZON_LATTES_DOWNLOAD_MAX_ATTEMPTS` |
| 404 or other 4xx | not found | `CurriculumUnavailable` (failed, no retry) |
| 500 on `estrutura` after the last attempt | not found / transient | failed download |
| XML that does not parse, `estrutura` without `cvdoc`, `NUMERO-IDENTIFICADOR` ≠ requested id, or empty `NOME-COMPLETO` | bad payload | `CurriculumUnavailable` |
| all 8 sections empty | no content | `CurriculumUnavailable` ("no CV content", private or removed CV) |

Attempts are counted **per CV**, not per request. Any request of a CV that is
still failing after its attempts fails the whole CV, and nothing is written
(FR-009). The cache file is written only after all 9 requests succeeded, to a
temporary file in the target folder and then moved into place with
`os.replace`.

**Rationale**: the outer loop (`_guarded` → `PortalStop`) already counts one
outcome per CV, so per-CV attempts keep spec 024's "5 failures in a row"
meaning one CV per failure. `requests` is already a dependency. The unknown-id
answer (500) looks the same as a server error, so it is retried once and then
counts as failed. It never becomes empty data.

**Alternatives rejected**: `httpx`/async (installed but not a declared
dependency, and concurrency stays at 3 anyway); retrying each request
separately (a CV with 9 requests could then take 9 × 2 attempts and break the
early-stop arithmetic); `urllib3.Retry` (it hides the attempts from the
logging and the stop).

## R4. Replacement for `is_curriculum_page`

**Decision**: `is_curriculum_bundle(path, lattes_id) -> bool` in
`src/core/logic/lattes_bundle.py` (pure, given the bytes). True only when the
file:

1. parses as JSON with `format == "horizon-lattes-api/1"`;
2. has `lattes_id` equal to the requested id;
3. has `estrutura.cvdoc` whose `NUMERO-IDENTIFICADOR` equals the id and whose
   `DADOS-GERAIS.NOME-COMPLETO` is not empty;
4. has all 8 section keys of R1 (a value may be empty);
5. has no section whose text looks like an HTML page.

`_download_lattes_to_cache` and `refresh_one` keep their structure. A file
that fails the check is deleted (new CV) or left out (refresh keeps the cached
copy), and the CV counts as `AccessCheckPage`, as spec 023 does today. The
client already raises `AccessCheckPage` for HTML answers, and the bundle check
is the second guard that keeps the `LattesDownloader(lattes_id, directory)`
test seam unchanged.

**Rationale**: the old check matched the HTML title `Currículo do Sistema de
Currículos Lattes (`. The new portal page title is "Currículo Lattes", but the
downloader no longer loads pages at all. The useful question is now "is this
a complete, matching API payload?", which covers the access check (HTML
instead of JSON/XML), wrong-id answers and partial files.

**Alternatives rejected**: matching the new page title (we never fetch the
page); checking only that the file exists (would accept HTML error pages).

## R5. Cache layout and transition from the HTML cache

**Decision**:

- New cache folder `cache/lattes_api/`, one file `<id16>` per CV (no
  extension, so `_LATTES_FILE = ^\d{16}$` and the manifest code stay as they
  are), holding the bundle (data-model.md §1).
- Same manifest `data/raw/lattes/download_manifest.json`. `dates()` lists only
  the files in the new folder, so on the first run every CV is "new". Old
  dates are overwritten by `record()` on success.
- Old scriptLattes HTML files `cache/<id16>` are removed one by one, only after
  `cache/lattes_api/<id16>` has been written for the same id (constitution,
  raw inputs rule 5: a cached item is replaced only after its new download
  succeeds).
- `cache/` stays in the spec 022/029 state bundle (`_BUNDLE_ITEMS`), so the new
  subfolder travels with no change.

**Rationale**: the HTML copies cannot be read once scriptLattes is gone, so
reusing them would make every CV fail conversion. A separate folder makes
"present" mean "present in the new format". A bundle is about 0.2-0.75 MB, so
about 435 × 0.35 MB ≈ 150 MB, the same order as the HTML cache.

**Alternatives rejected**: same folder with format sniffing (every
`exists()` call in rotation, prefetch and retry would need format awareness);
gzip bundles (smaller, but harder to inspect, and the state bundle is
compressed anyway); a new manifest file (no benefit, more moving parts).

## R6. Converter: shape and rules

**Decision**: `src/core/logic/lattes_api_converter.py`, pure:
`convert_bundle(bundle: dict) -> dict` returns the scriptLattes JSON shape
(contracts/lattes-json.md). A small flow step writes it to
`data/lattes_json/{index:02d}_{name}_{id16}.json`. The file name rule is
copied from scriptLattes (`re.sub(r"[^\w\s-]", "", name)`, then
`re.sub(r"[-\s]+", "-", …)`, with the index being the position in
`lattes.list`, 0-based), so `source_file` values in tracking stay the same.

Text rules applied to every XML attribute and JSON text value:

1. `html.unescape` until the value stops changing (at most 3 passes). The API
   escapes twice (`&amp;amp;`, `&amp;#10;`, `&amp;#65279;`), while the old HTML
   path gave decoded text.
2. Collapse whitespace runs to one space and strip. HTML rendering did this:
   the resume of one sampled CV differed only by a double space until this
   rule was added.
3. Map C1 control characters (U+0080-U+009F, which appear in some texts as
   cp1252 smart quotes, for example `\x93…\x94`) to their cp1252 characters.
   Any that cannot be mapped are dropped.

Readers decide by key presence, so the converter always writes every key a
reader reads, with the same empty value scriptLattes wrote (`""`, `[]`, `{}`,
or `None` for project fields scriptLattes nulled).

**Rationale**: FR-002. No reader changes. The pure function is unit-testable
from fixtures with no network (FR-010).

### Field mapping (summary; the full table is in data-model.md §2)

- **Personal info**: `nome_completo` ← `NOME-COMPLETO`; `nome_citacoes` ←
  `NOME-EM-CITACOES-BIBLIOGRAFICAS`; `id_lattes` ← `NUMERO-IDENTIFICADOR`;
  `url` = `http://lattes.cnpq.br/<id16>`; `atualizacao_cv` = `DATA-ATUALIZACAO`
  as `dd/mm/yyyy`; `texto_resumo` = `TEXTO-RESUMO-CV-RH` +
  `" (Texto informado pelo autor)"` when not empty (the old HTML suffix,
  present in the reference resume of every sampled CV).
- **Education**: one item per child of `FORMACAO-ACADEMICA-TITULACAO` except
  `POS-DOUTORADO` and `LIVRE-DOCENCIA` (scriptLattes read only the
  "Formação acadêmica/titulação" block; the reference holds no such degrees).
  `tipo` = `"{label} em {NOME-CURSO}"` with the labels and the
  "em andamento"/"interrompida" forms of data-model.md §2.2. `nome_instituicao`
  = `"{NOME-INSTITUICAO}, {SIGLA}, {País}"` from
  `INFORMACOES-ADICIONAIS-INSTITUICOES` (as the HTML printed it).
  `descricao` = `"Título: {title}[, Ano de obtenção: {year}]. Orientador:
  {name}. Coorientador: {name}. Bolsista do(a): {agency}."`, with absent parts
  left out.
- **Projects**: `PROJETO-DE-PESQUISA` under `PARTICIPACAO-EM-PROJETO`, grouped
  by `NATUREZA` (`PESQUISA`/`EXTENSAO`/`DESENVOLVIMENTO`; `OUTRA` is dropped,
  as scriptLattes did not export "Outros projetos"). `ano_conclusao` = `ANO-FIM`
  or `"Atual"`. `descricao` = `["Descrição: {DESCRICAO-DO-PROJETO}"]`.
  `integrantes` from `INTEGRANTES-DO-PROJETO` (`NOME-COMPLETO`;
  `FLAG-RESPONSAVEL=SIM` → `Coordenador`, otherwise `Integrante`).
  `financiadores` from `FINANCIADOR-DO-PROJETO` (`NOME-INSTITUICAO`, items with
  an empty name skipped; `tipo_apoio` from `NATUREZA` through the label table).
- **Production**: articles from `ARTIGO-PUBLICADO`; full conference papers from
  `TRABALHO-EM-EVENTOS` with `NATUREZA="COMPLETO"`; books and chapters;
  technical production and patents by element (data-model.md §2.5). `doi` =
  `"http://dx.doi.org/" + DOI` (the scriptLattes form; `normalize_doi` makes
  both equal anyway). `autores` = `NOME-PARA-CITACAO` in `ORDEM-DE-AUTORIA`
  order, joined with `" ; "`. `paginas` = `"{inicial}-{final}"`.
- **Advisorships**: buckets `pos_doutorado/doutorado/mestrado/especializacao/
  tcc/iniciacao_cientifica/outros` from the element tag and `NATUREZA`.
  `tipo_trabalho` is the value scriptLattes produced for well-formed HTML
  (data-model.md §2.6). `titulo` ← `TITULO` (concluded) or `TITULO-DO-TRABALHO`
  (in progress); `orientando` ← `NOME-DO-ORIENTADO` / `NOME-DO-ORIENTANDO`;
  `instituicao` per R7 (bug-compatible).
- **Awards**: `descricao` = `"{NOME-DO-PREMIO-OU-TITULO}, {NOME-DA-ENTIDADE-PROMOTORA}."`,
  `ano` ← `ANO-DA-PREMIACAO` (matches the `awards_canonical.json` titles).
- **Languages**: `nome` ← `DESCRICAO-DO-IDIOMA`; `compreende/fala/le/escreve` ←
  `BEM`→`Bem`, `RAZOAVELMENTE`→`Razoavelmente`, `POUCO`→`Pouco` (what
  `_proficiency_level` reads).
- **Professional activities**: one item per `VINCULOS` of each
  `ATUACAO-PROFISSIONAL`, in the shape of `AtuacaoProfissional.json()`
  (data-model.md §2.4).

**Result on the 3 sampled CVs** (prototype, run through the real
`LattesParser` and `person_name_rules.advisor_name`):

| Area | Equal | Differences and their cause |
|------|-------|-----------------------------|
| personal info (name, resume, lattes id, citation names, URL) | 15/15 | none |
| education: degree, course, years, advisor, co-advisor | 11/11 | none |
| education: institution | 10/11 | 1 old garbage value, D2 |
| education: thesis title | 6/11 | 5 old titles polluted with portal text, D1 |
| projects: same set by normalized name | 50/50 | none |
| projects: members, roles, first sponsor | 47/50 | CV edited since the cached copy (R9) |
| projects: description text | most | D4/D5 (encoding, line breaks) |
| articles + full papers: same (title, year) set | 61/61 | 1 old title garbled by HTML parsing, D3 |
| journal, volume, pages, DOI | all but `&` | fixed by text rule 1 |
| advisorships (title, student, year, type, status, institution) | 132/144 | 6 old titles or students split at ". ", D6; 6 CV edits or BOM, R9 |
| advisorship natures (nature, type, status) | equal distributions on all 3 CVs | none |

## R7. Bug-compatible values versus fixes

**Decision**: when an old value is a **deterministic** function of the
source, reproduce it, even when it is odd, if a reader puts it into an
identity key or a stored field. When the old value came from **text splitting
that broke** on the content (titles cut at ". ", portal text glued on, wrong
column), emit the correct value from the XML and list it as an intentional
difference (D1-D8).

Reproduced on purpose (B1-B4), each covered by a converter test:

- **B1 Advisorship institution, truncated at the last comma.** scriptLattes
  did `rpartition(", ")` on `"<institution>[, <agency>]"`. So
  "Instituto Federal de Educação, Ciência e Tecnologia do Espírito Santo"
  became "Instituto Federal de Educação" when no agency was given. The value
  is part of the advisorship identity key (`advisorships.py`, title, student,
  year, type, institution). The converter rebuilds the same string from
  `NOME-DA-INSTITUICAO`/`NOME-INSTITUICAO` + `NOME-DA-AGENCIA` and applies the
  same `rpartition`. Verified: 76/86, 46/48 and 10/10 equal on the sample.
- **B2 In-progress "other" advisorships prefixed with their nature.** The old
  value was `"Orientação de outra natureza. <truncated institution>"` (110
  items in the reference). It is reproduced as
  `"{NATUREZA}. {B1 value}"` for `OUTRAS-ORIENTACOES-EM-ANDAMENTO`.
- **B3 In-progress and interrupted degrees.** The old `tipo` was
  "Doutorado em andamento em X" and "Graduação interrompida em 2002 em X". The
  parser splits it at the first " em ", which gives course names such as
  "andamento em X" (85 items) and "2002 em X" (13 items). Course name is the
  education title in the natural key, so the converter emits the same `tipo`
  forms.
- **B4 `tipo_trabalho` per bucket.** The converter emits the value
  scriptLattes produced for well-formed HTML: concluded IC →
  "Trabalho de Conclusão de Curso"; "outros" concluded → "Trabalho";
  post-doctorate → "". The parser's existing `pos_doutorado` → PhD Thesis quirk
  ("doutorado" is a substring) is kept, because the parser is unchanged.

**Rationale**: horizon ids and their aliases are a published contract
(constitution, rule 4). Changing identity inputs for thousands of records as
a side effect of a transport change would churn ids, while the Clarification
requires equality for read fields. Fixes that are safe (garbage that never
matched anything) are taken now. Fixes that move keys (B1-B4) belong in a
follow-up spec with its own rule version and alias plan.

**Alternatives rejected**: fix everything now (large id churn, mixed with an
outage fix); reproduce every old artefact, garbage included (would need an
HTML-like text renderer and would keep known-wrong data).

## R8. Intentional differences (FR-003)

Each one is checked by a converter test over synthetic fixtures. The
verification script (R10) counts them on the real data.

| # | Field (reader) | Old (scriptLattes) | New (API) | Scale in reference | Why accepted |
|---|----------------|--------------------|-----------|--------------------|--------------|
| D1 | `formacao_academica[].descricao` → `thesis_title` | title followed by the portal's Oasisbr paragraph ("O Portal Brasileiro de Publicações…") | the clean `TITULO-DA-DISSERTACAO-TESE`/`…TRABALHO-DE-CONCLUSAO…` | 290 of 1943 | the old value was scraped page text, not the title |
| D2 | `formacao_academica[].nome_instituicao` → institution | "(Carga Horária: 480h)" for specializations and similar courses (the institution went into `descricao`) | `NOME-INSTITUICAO, SIGLA, País` | 425 of 1943 | wrong column; it creates fake organizations |
| D3 | article/paper `titulo` | rare titles garbled by HTML splitting (event name taken as the title) | XML title | about 1 in 60 sampled | the old value is not the title |
| D4 | text with `&`, quotes, BOM, line breaks | decoded by the HTML parser; line breaks shown as spaces | the same after double `unescape` + whitespace collapse | broad, but values become equal | made equal; listed because collapse also applies where the HTML kept a line break |
| D5 | project `descricao`, cp1252 smart quotes | "?" (characters lost) | "“", "”" (`\x93`/`\x94` decoded as cp1252 → Unicode quotes) | a few projects | the old text lost characters |
| D6 | advisorship `titulo` and `orientando` when the title contains ". " | title cut at the last ". ", and the start of the title glued to the student | full title; clean `NOME-DO-ORIENTADO` | 4 of 144 sampled | fixes the branch-036 problem at its source; `clean_student_name` still applies |
| D7 | `descricao` texts (education, projects) beyond the parts that are read | full HTML paragraph (keywords, "Grande área", "Setores de atividade") | only the parts listed in R6 | every item | these words are not read; only the source-record payload (tracking export) changes |
| D8 | `informacoes_pessoais.sexo`, `endereco_profissional`, `rotulo`, `periodo` | from the HTML page header | `""` | every CV | not in the API sections we fetch; see R12 (`bolsa_produtividade` moved to D17) |
| D9 | keys no reader reads (`linhas_de_pesquisa`, `eventos`, `producao_artistica`, `artigos_aceitos`, `resumos_*`, `apresentacoes_trabalhos`, `textos_jornais`, `outras_producoes`, `areas_de_atuacao[].descricao_completa`, `idiomas[].proficiencia_completa`, project `tipo`, activity `disciplinas/linhas_pesquisa/atividades`) | present | left out or empty | n/a | allowed by FR-002 (keys no flow reads) |
| D10 | `estatisticas` | counts over the old lists | the same counts over the new lists | n/a | derived |
| D11 | `producoes`, advisorship and project order | HTML page order | XML order (by `SEQUENCIA-*`) | n/a | readers do not depend on order (spec 020 dedupe uses the smallest canonical hash) |
| D12 | `patentes_registros.programas_computador` / `.patentes` / `.desenhos_industriais` → research productions | always empty: scriptLattes never parsed them (0 of 3645 research productions in the reference; one sampled CV has 4 registered programs that are missing from the export) | items from `SOFTWARE` with `REGISTRO-OU-PATENTE`, `PATENTE`, `DESENHO-INDUSTRIAL` | a few per CV that has them | data that was lost; `parse_technical_productions` already reads these keys. New production type names appear (`programas_computador`, …). |
| D13 | `atuacao_profissional[].instituicao` (spec 034 split) | `"Name, ACR, Country"` from the page, often cut at a comma ("Universidade Federal de") | `"Name, ACR, Country"` when `formacao` lists the institution, else `"Name"` | most activities | the API `atuacoes` section has no acronym or country; the old values were often broken anyway |
| D15 | `atuacao_profissional[]` dated activities | one row per dated activity (teaching, administration, councils, research, internships…): 5,369 of the 9,368 rows of 2026-11-23, unique by institution and period | the same rows from the `ATIVIDADES-DE-*` children, without project participations | about 5,900 rows; 96% of the old activity rows match by institution and period | the first converter mapped only `VINCULOS` and lost them (found comparing the local run of 2026-11-27 with the 11-23 export). Project participations were never rows in the old export |
| D16 | `atuacao_profissional[]` reviewing and editorial roles | not rows: the Lattes page lists them in their own sections (6 such rows in the 9,368 of 2026-11-23) | left out: a bond whose free text is `Revisor de periódico`, `Revisor de projeto de fomento`, `Membro de comitê assessor` or `Membro de corpo editorial` | 856 rows at 562 journals and agencies in the 435 CVs of 2026-11-27 | the API stores them as an `ATUACAO-PROFISSIONAL` with a free-text bond at the journal or agency, so the first D15 run counted them as jobs. Hand-typed variants ("Consultor Ad Hoc") stay, as before. Keeping them as their own category is left to a later spec |
| D17 | `informacoes_pessoais.bolsa_produtividade` | grant text from the HTML header | `Bolsista de {description} do CNPq[ - Nível {category}]` from `estrutura.cvdoc.BOLSA` for PQ/DT/"Produtividade..." grants, else `""` | scale 10 of 435 CVs (2026-11-30) | the grant is in the `BOLSA` block of `estrutura` (spec 044), so R12 is superseded for this field. Known limitation: FAPES/FUNDECT grants are not in the CNPq block and stay missing (backlog TD-064) |
| D14 | `ano` of productions; productions with no year | n/a | year from `ANO`, `ANO-DO-*`, then any other `ANO-*` (patents, trademarks and designs: `ANO-DESENVOLVIMENTO`; cultivars: `ANO-SOLICITACAO`). Articles, papers, books, chapters, technical productions and registrations that still have no year are left out | 3 items in the 435 CVs of 2026-11-26 (2 software, 1 paper) | found in the first full local run: `articles.year` and `research_productions.year` are NOT NULL, and one undated item rolled back the whole CV (spec 021). 42 of 435 CVs lost their profile, projects, articles and degrees that way |
| D17 | `premios_titulos[]` → `awards` | at most one award per researcher: 180 awards for 180 researchers in the export of 2026-11-28 | every `PREMIO-TITULO` item, deduped inside one CV by (title, year) (commit 1989672) | 885 awards for 183 researchers in the weekly of 2026-12-02, no duplicate (researcher, title, year) | data that was lost (the old export never held two awards of one researcher); recorded after the first weekly on main |

`authors_str` (`autores`) is copied only into the source-record payload. No
entity reads it. It is joined with `" ; "`, while the old HTML had irregular
spacing around the CV owner's name. Splitting it on `;` and stripping gives the
same names.

## R9. Differences that are CV edits, not conversion

Some sample differences come from the reference copy being up to 4 weeks old
(spec 023 rotation): a project end year, a member name made longer, a swapped
coordinator, a sponsor renamed, and two advisorships added. They are not
conversion differences. The verification script (R10) compares only CVs whose
`DATA-ATUALIZACAO` is not later than the reference copy's `atualizacao_cv`,
and reports the others apart.

## R10. Verification against real data (FR-003, SC-002)

**Decision**: two levels.

1. **Committed, offline**: `tests/test_lattes_api_converter.py` runs on
   synthetic fixtures under `tests/fixtures/lattes_api/`: a bundle made by hand
   with fake names (for example "Pessoa Exemplo Um") that covers every mapping
   branch, B1-B4 and D1-D6, empty sections and a double-escaped entity, plus
   the expected scriptLattes-shaped JSON written by hand from the scriptLattes
   rules. The equality test runs the real `LattesParser` (and
   `advisor_name`) over both and compares the parsed rows, field by field.
2. **Local only, never committed**: `src/scripts/compare_lattes_conversion.py`
   reads `cache/lattes_api/` (after a ≤10-CV sample run) and the
   `source_records_canonical.json` of a given export zip, and prints **counts
   only**: per area, equal, D-numbered differences, unexplained differences,
   CV-edit exclusions. A `--show` flag prints values for local debugging. It
   writes nothing under `data/exports` or `data/reports` (constitution V).
   SC-002 is met when the unexplained count is 0.

**Alternatives rejected**: committing anonymized real CVs (anonymizing free
text such as titles and resumes is unreliable, and FR-010 forbids real
personal data); a byte-level JSON diff (it would flag D7/D9 noise).

## R11. Total-failure signal (FR-008)

**Decision**: `is_total_failure(counts) -> bool` in
`src/core/logic/raw_rotation.py`: `attempted = new + refreshed + failed` (the
`stopped` CVs were not attempted); true when `attempted ≥ 1` and
`new + refreshed == 0`. `download_lattes_flow` first converts every cached
bundle (so later phases read the stored copies), then raises
`LattesTotalFailure("all N Lattes downloads failed: failed=F not_tried=S")`.
The Prefect flow ends Failed and `app.py` exits 1. The orchestrator records a
non-critical failure (`lattes_download` is `critical=False` and not in
`_ARCHIVE_GATE`), so later phases and the archive still run. Telegram shows
✗, and the spec 040 Slack notice says "passou com avisos" with
"Fases com falha: lattes_download". When the early stop also fired, the
existing `record_portal_stop` line gives the failed/not-tried counts.

Accounting: recovered CVs (spec 025 second try) count as successes, because
`failed` already leaves them out. A run where every CV was reused
(`attempted == 0`) never raises.

**Alternatives rejected**: making the phase critical (a portal outage would
fail the weekly and block the archive, which the Clarification rejects); a
warning in the log only (that is what hid this outage).

## R12. `bolsa_produtividade` and other header fields

**Decision**: the header fields other than the grant are written as `""`.
Superseded for `bolsa_produtividade` by D17 (spec 044): it is filled from
`estrutura.cvdoc.BOLSA`, not from `indicadores/preview` as first suggested.
The original decision follows.

Original decision: written as `""`. The docentes report's "bolsistas PQ" count
read 0 until a source was found.

**Rationale**: no fetched section has it. Guessing a source (`estrutura` has
`IN-DGP` and `ATUACAO-PROFISSIONAL.enquadramento`, not the CNPq grant) would
risk wrong data. No ingestion reader uses it.

## R13. `HORIZON_RULE_VERSION` policy (FR-007)

**Decision**: the implementation sets `HORIZON_RULE_VERSION = 9` with the
comment line

```
# 9 (branch 043): Lattes CVs come from the new CNPq API instead of the
# scriptLattes page scraping, so every content hash changes and some values
# are corrected (spec 043 research R8); a database written before is rebuilt
# once.
```

Merge-time check (a task in tasks.md): if `main` still has 7 when 043 merges
(042 not merged yet), change it to 8 before merging and note in the PR that
042 must rebase to 9. The two branches edit the same line, so the merge
conflict forces this check either way.

**Rationale**: Clarification Q2. The bump triggers
`_reset_if_rule_version_changed`, so the run rebuilds once instead of relying
on changed content hashes (D1-D6 change stored values, so a clean rebuild
also keeps idempotency checks meaningful). Skipping a number is harmless,
because only equality with the stored value matters.

**Dependency**: US1 scenario 3 ("Não se aplica" rejected) needs the spec 042
rules. The converter writes the advisor as `"Orientador: <name>."` into
`descricao`, so `advisor_name` from whichever `person_name_rules.py` is merged
applies unchanged. The test for that scenario is marked to run once 042 is on
`main`.

## R14. Review of the remaining scriptLattes uses (FR-011)

Real imports of the `scriptLattes` package exist **only** in
`src/flows/lattes/download.py` (`scriptLattes.baixaLattes`,
`scriptLattes.run`) and its test. Everything else is a comment, docstring or
name.

| File | What it has | Decision |
|------|-------------|----------|
| `src/flows/lattes/download.py` | `patch_script_lattes_runtime`, `_script_lattes_downloader`, `run_script_lattes_real`, `validate_script_lattes_runtime` (Playwright check), `generate_config`, `ScriptLattesRuntimeError`, the effective-list file | remove all of them. The Playwright check goes from this flow, because Playwright stays for the SigPesq agent. `ScriptLattesRuntimeError` → `LattesDownloadError` (`AccessCheckPage` subclasses it). |
| `src/core/logic/lattes_generators.py` | `LattesConfigGenerator` (scriptLattes config), `LattesListGenerator` (writes `lattes.list` from DB rows) | delete `LattesConfigGenerator` and its test; keep `LattesListGenerator` (the `lattes.list` contract stays) |
| `src/core/logic/strategies/script_lattes_mock.py` | `ScriptLattesMock`, imported by nothing | delete |
| `src/adapters/sources/lattes_parser.py` | docstring "(scriptLattes style)" | reword to "(Lattes JSON shape, contracts/lattes-json.md)". No logic change (FR-002). |
| `src/flows/lattes/complete.py`, `complete_projects.py` | docstrings "using scriptLattes" | reword |
| `src/flows/lattes/cv_document.py` | `UNIDENTIFIED_NAME` check (TD-022) | keep: harmless, and it still guards old JSON files; reword the comment |
| `src/scripts/generate_docentes_executive.py` | comment | reword |
| `tests/test_download_lattes_flow.py` | scriptLattes patch tests and the spec 029 stdout test | replace with tests of the API downloader and the conversion step |
| `tests/test_idempotent_rerun.py` | comment | reword |
| `requirements.txt`, `pyproject.toml` | `scriptLattes @ git+…@v0.8.0` | **remove**: after the changes above nothing imports it. Check with `git grep -n "import scriptLattes\|from scriptLattes"` (a task). |
| `Makefile` (help text), `README.md`, `.github/workflows/weekly-etl.yml` (comment), `docs/flows-and-entrypoints.md`, `docs/operations/automation.md` | prose | update |
| older `docs/` reports, backlog, requirement notes | history | leave (historical records) |

**Pin decision**: the pin goes in this branch. After the planned changes no
code imports scriptLattes. scriptLattes also brought `Playwright` usage into
this flow, but Playwright stays a direct dependency for SigPesq.

## R15. Architecture placement (constitution I)

- Port: `src/core/ports/lattes_source.py`: `ILattesCurriculumSource.fetch(lattes_id) -> LattesBundle`.
- Adapter: `src/adapters/sources/lattes_api_client.py`: the HTTP implementation (R3).
- Core logic (pure, no adapter imports): `lattes_bundle.py` (bundle model,
  `is_curriculum_bundle`), `lattes_api_converter.py` (R6/R7),
  `raw_rotation.is_total_failure` (R11).
- Flow: `src/flows/lattes/download.py` wires the adapter into the existing
  `LattesDownloader(lattes_id, directory)` seam and writes the JSON files.

`lattes_projects.py` imports `src.adapters.sources.lattes_parser` from core
logic, an existing violation that this spec does not touch (no reader change,
FR-002). It is recorded in plan.md Complexity Tracking.
