# Handoff: Lattes downloads fail after the CNPq portal moved (proposed spec 043)

Written 2026-11-26, from a local `make weekly-flows` run and manual checks on
the same day.

## Problem

Every Lattes CV download fails. The local weekly run of 2026-11-26 logged:

```
Failed to download Lattes 7669424892183133, skipping: scriptLattes did not create the cache file for Lattes ID 7669424892183133
portal given up: lattes reason=failures_in_a_row limit=5 failures after=18.7s failures=5 successes=0
downloads lattes: new=0 refreshed=0 reused=0 failed=7 reused_after_failure=0 stopped=428
```

The phase still exits 0, because the early stop is non-critical (spec 024). In
CI the run falls back to stored copies with no error, so the Lattes data stops
updating while the weekly run looks green.

## Cause

scriptLattes `v0.8.0` (pinned in `requirements.txt`, also the latest upstream
tag) downloads a CV in two steps:

1. It opens `http://lattes.cnpq.br/<id16>` and expects a redirect to
   `buscatextual.cnpq.br/buscatextual/visualizacv.do?id=K…`. It reads the
   10-character id from that URL (`_get_lids_10_16`).
2. It opens `preview.do?metodo=apresentar&id=<id10>`, calls `abreCV()` and
   stores the HTML.

`http://lattes.cnpq.br/<id16>` now redirects (302) to the new portal
`https://busca-cv-lattes.cnpq.br/curriculo/<id16>`, which is an Angular app. No
10-character id appears in that URL, the page or any of its API calls. Without
that id, `collect_html_cvs` skips the CV and stores nothing, with no error.
`bounded_baixa_cv_lattes` in `src/flows/lattes/download.py` then raises "did
not create the cache file".

## Checked workarounds that do not work

- `buscatextual.cnpq.br/buscatextual/visualizacv.do?id=<id16>` serves only the
  reCAPTCHA access-check page. Spec 023 already treats that page as a failed
  download (`is_curriculum_page`).
- `preview.do?metodo=apresentar&id=<id16>` returns a JBoss server error.
- No 10-character ids are stored anywhere: not in `cache/` and not in
  `data/exports/exports_canonical.zip`.

## The new public API

The new page loads its data from a public API keyed by the 16-digit id:

```
https://busca-cv-lattes-api.cnpq.br/busca-textual-api/v1/busca-curriculo/cv/<id16>/estrutura
.../cv/<id16>/uri
.../cv/<id16>/secao.xml?secao=formacao      (also: atuacoes, enderecos, licencas, ...)
.../cv/<id16>/orientacoes?idiomaAplicacao=2
.../cv/<id16>/bancas?idiomaAplicacao=2
.../cv/<id16>/producao/sequencias
.../cv/<id16>/producao/por-sequencias?idiomaAplicacao=2
.../cv/<id16>/autores-cnpq?incluirCapitulos=true
.../cv/<id16>/redes-sociais
.../cv/<id16>/citacoes
.../cv/<id16>/secoes/has-content?idiomaAplicacao=2
.../indicadores/preview?idLattes=<id16>
.../sumulas/<id16>/publicas                  (404 for the tested CV)
```

A plain `curl` with a browser User-Agent, without login or captcha, got HTTP 200
and `application/xml` for `secao.xml?secao=formacao`. The response is CNPq's
standard Lattes XML, for example:

```xml
<formacao>
  <FORMACAO-ACADEMICA-TITULACAO>
    <GRADUACAO ANO-DE-CONCLUSAO="2014" ANO-DE-INICIO="2009" NOME-CURSO="<course>"
      NOME-DO-ORIENTADOR="<advisor name>"
      NOME-INSTITUICAO="Universidade Federal do Espírito Santo" .../>
```

The advisor is a separate attribute (`NOME-DO-ORIENTADOR`), not free text. The
spec 042 rules (`person_name_rules.py`) still apply to its value, because
owners type values like "Não se aplica" into the field.

Only one CV was tested, with a single call per endpoint. Nothing is known yet
about rate limits or the behaviour under load for 435 CVs × about 15 calls.

## What the fix has to cover

1. A downloader that fetches a CV from the new API over HTTP, by 16-digit id,
   in place of the scriptLattes page scraping. It has to keep the existing
   cache, rotation, early stop, retry and access-check behaviour (specs 021,
   023, 024) where it still applies.
2. A converter from the API responses into the JSON shape that
   `src/core/logic/strategies/lattes_projects.py`,
   `src/flows/lattes/projects.py` and the advisorship flow read today from
   `data/lattes_json/*.json`. Compare it field by field against an existing
   scriptLattes JSON, for example from the `restore-weekly` state, or against
   the raw payloads in `source_records_canonical.json` in
   `data/exports/exports_canonical.zip`.
3. Replacing the old-page check `is_curriculum_page`, which matches the old
   title `Currículo do Sistema de Currículos Lattes (`. The new page's title is
   "Currículo Lattes".
4. The spec 021 skip check: the source format changes, so every CV's content
   hash changes. Decide whether that means a one-time rebuild through a
   `HORIZON_RULE_VERSION` bump, as specs 036, 041 and 042 did.
5. A loud signal when every Lattes download fails, so the weekly run can't go
   stale without anyone noticing.
6. The unit tests in `tests/test_project_files_strategy.py` and the download
   tests must not need network access. Use recorded API responses as fixtures.

## Local state on 2026-11-26

- `.venv` was rebuilt on Python 3.14, and the Playwright browser was downloaded
  again. Do not use `uv run`: it deletes `.venv` (pyproject allows Python 3.10,
  but `libbase` needs 3.12). Use `.venv/bin/python`.
- The local `db/horizon.db` was built by the failed run, without Lattes data.
- `data/exports/*.zip` hold that run's incomplete output. They are not part of
  this work and must not be committed.

## Related

- Spec 042 (`042-person-name-rules` branch): advisor name rules, rule version 8.
- Specs 021 (skip unchanged documents), 023 (access-check page), 024 (portal
  early stop).
