# Contract: CNPq Lattes API, as consumed (spec 043)

The external interface the downloader relies on. This is what was observed on
2026-11-26 (research R1-R3). The API is undocumented and public. Any change to
it must surface as failed downloads (FR-008), never as empty data.

Base: `https://busca-cv-lattes-api.cnpq.br/busca-textual-api/v1/busca-curriculo`

Request headers: `User-Agent: Mozilla/5.0 (X11; Linux x86_64; rv:130.0)
Gecko/20100101 Firefox/130.0`, `Accept: application/json, application/xml,
*/*`. No cookies, no login, no captcha token.

Timeout per request: 10 s connect, 60 s read.

## Requests per CV (in this order, sequential inside one worker)

| # | Method | Path | Expected success |
|---|--------|------|------------------|
| 1 | GET | `/cv/{id16}/estrutura` | 200 `application/json` `{"cvid": str, "cvdoc": "<JSON string>"}` |
| 2-9 | GET | `/cv/{id16}/secao.xml?secao={name}`, name ∈ `formacao, atuacoes, producoes, orientacoes, premios-titulos, idiomas, areas-atuacao, bancas` | 200 `application/xml` (a standard Lattes XML fragment), or 204 with an empty body |

`cvdoc` keys read: `NUMERO-IDENTIFICADOR`, `DATA-ATUALIZACAO` (`ddmmyyyy`),
`DADOS-GERAIS.NOME-COMPLETO`, `DADOS-GERAIS.NOME-EM-CITACOES-BIBLIOGRAFICAS`,
`DADOS-GERAIS.RESUMO-CV.TEXTO-RESUMO-CV-RH`.

Section roots seen: `formacao`, `ATUACOES-PROFISSIONAIS`, `producoes`,
`orientacoes` | `ORIENTACOES-CONCLUIDAS` | `ORIENTACOES-EM-ANDAMENTO`,
`PREMIOS-TITULOS` | `premios-titulos` (empty), `IDIOMAS`, `AREAS-DE-ATUACAO`,
`bancas`-like. The converter never relies on the root tag.

## Response classification (per request)

| Observation | Class | Downloader action |
|-------------|-------|-------------------|
| 200 with a body that parses (JSON for #1, XML for #2-9) | ok | keep |
| 204, or 200 with an empty root element | empty | keep as `""` |
| any status with `Content-Type: text/html`, or a body starting with `<!doctype html` / `<html`, or a body that mentions `recaptcha` | access check | raise `AccessCheckPage` (spec 025 second try; counts towards the spec 024 stop) |
| 429, 500-599, timeout, connection error | transient | failed attempt; sleep `max(HORIZON_LATTES_DOWNLOAD_RETRY_SLEEP_S, Retry-After)` with `Retry-After` capped at 300 s (seconds or HTTP-date); repeat the **whole CV** up to `HORIZON_LATTES_DOWNLOAD_MAX_ATTEMPTS` (default 2) |
| 400-499 other than 429 | unavailable | raise `CurriculumUnavailable`, no retry |
| body that does not parse; `cvdoc` missing; id mismatch; empty name; all 8 sections empty | unavailable | raise `CurriculumUnavailable`, no retry |

Known answers: an unknown id gives 500 on #1 (it is retried, then fails) and
204 on #2-9. An unknown section name gives 204, so section names are constants
and are covered by a test.

## Not used (and why)

`secoes/has-content` (wrong for some CVs), `patentes` (same content as
`producoes/PRODUCAO-TECNICA`), `orientacoes?idiomaAplicacao=2`,
`producao/sequencias`, `producao/por-sequencias` (POST, display JSON),
`bancas?idiomaAplicacao=2`, `autores-cnpq`, `redes-sociais`, `citacoes`,
`indicadores/preview`, `sumulas/{id}/publicas` (404), `uri`.

## Environment knobs (existing, unchanged meaning)

| Variable | Default | Meaning |
|----------|---------|---------|
| `HORIZON_LATTES_DOWNLOAD_WORKERS` | 3 | parallel CVs |
| `HORIZON_LATTES_DOWNLOAD_MAX_ATTEMPTS` | 2 | attempts per CV |
| `HORIZON_LATTES_DOWNLOAD_RETRY_SLEEP_S` | 30 | sleep between attempts (minimum) |
| `HORIZON_LATTES_STOP_AFTER_FAILURES` (spec 024) | 5 | early stop after N failed CVs in a row |
| `HORIZON_LATTES_RETRY_WORKERS` / `HORIZON_LATTES_RETRY_PAUSE_MIN` (spec 025) | as today | second try of access-check CVs |
| `HORIZON_LATTES_PREFETCH` | on | `0` skips the download and only converts the cache |

New:

| Variable | Default | Meaning |
|----------|---------|---------|
| `HORIZON_LATTES_API_BASE` | the base above | override for tests or a future move |
| `HORIZON_LATTES_SAMPLE` | unset | integer ≤ 10: download only the first N listed ids that need a download (planning/measurement run, quickstart step 3); logs calls, bytes and time per CV |
