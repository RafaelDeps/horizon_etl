# Fluxos e Entrypoints

## Entry points principais

Os pontos de entrada mais relevantes hoje sao:

- `make full-refresh`
- `make pipeline-serra`
- `make ingest-sigpesq`
- `make ingest-lattes-full`
- `make export-canonical CAMPUS=Serra`
- `python app.py full_pipeline Serra data/exports`
- `python app.py all_sources Serra`
- `python app.py sigpesq`
- `python app.py cnpq_sync Serra`

## Organizacao dos flows

Os flows agora ficam separados por origem ou responsabilidade:

- `src/flows/sigpesq/`: grupos, projetos, planos de trabalho e flow SigPesq completo.
- `src/flows/lattes/`: download, projetos, orientacoes e flow Lattes completo.
- `src/flows/cnpq/`: sincronizacao de grupos CNPq.
- `src/flows/exports/`: exportacao canonica, marts e grafo de pessoas.
- `src/flows/pipelines/`: pipelines operacionais que combinam ingestao e exportacao.
- `src/flows/all.py`: flow geral de ingestao que chama todas as fontes.

Nao ha wrappers de compatibilidade no topo de `src/flows`; use sempre os caminhos
por pasta, como `src.flows.sigpesq.all` ou `src.flows.exports.canonical_data`.

## Comando recomendado para refresh completo

O comando mais importante para operacao e:

```bash
make full-refresh
```

Ele executa:

1. limpeza do banco local
2. recriacao do schema
3. subida do Prefect Server local
4. execucao do pipeline unificado para todos os campi

## Fluxo unificado

O `full_ingestion_pipeline` coordena, em alto nivel:

1. ingestao SigPesq
2. ingestao Lattes
3. sincronizacao CNPq
4. exportacoes canonicas
5. geracao de marts
6. escrita de reports operacionais

## Lattes

O download de curriculos Lattes (spec 043) usa a API publica do CNPq
(`busca-cv-lattes-api.cnpq.br`) por HTTP: 9 requisicoes por curriculo
(`estrutura` e 8 secoes XML). Cada curriculo vira um arquivo
`cache/lattes_api/<id>`, escrito so quando as 9 requisicoes deram certo, e o flow
o converte em `data/lattes_json/*.json` no formato que os leitores ja usam
(`src/core/logic/lattes_api_converter.py`). Nao ha navegador nesse passo; o
Chromium do Playwright serve so ao agente do SigPesq (spec 039). Endereco da API:
`HORIZON_LATTES_API_BASE`.

O flow baixa em paralelo os curriculos ausentes e uma parte rotativa dos
guardados (spec 023). O padrao usa 3 workers. Ajuste com
`HORIZON_LATTES_DOWNLOAD_WORKERS`; desative com `HORIZON_LATTES_PREFETCH=0` (so
converte o cache). `HORIZON_LATTES_SAMPLE=N` (ate 10) limita a execucao aos N
primeiros curriculos a baixar e registra chamadas, bytes e segundos de cada um.

Falha total (spec 043): se pelo menos um download foi tentado e nenhum deu
certo, o flow converte as copias guardadas, registra
`Lattes total failure: ...` e termina com falha (saida 1). A fase continua nao
critica na weekly: as fases seguintes usam as copias guardadas.

### Team lookup and per-CV timing logs (spec 015)

Team matching (`TeamSynchronizer.ensure_team`) reads `teams(id, name)` once per
loader and answers each record from memory. On a miss it first reads only the
teams created since its last read (for example research groups created by
another loader), and only then creates a team.

At the end of each loader's work, one INFO line summarises the lookup:

```text
Team lookup [lattes_advisorships]: loaded=3941 hits=1862 created=7844 refreshes=7844 refresh_found=0 failed=0
```

| Counter | Meaning |
|---|---|
| `loaded` | Teams read when the lookup was built |
| `hits` | Records answered from the lookup with no query |
| `created` | Teams created because no team matched |
| `refreshes` | Incremental reads (`id > last seen id`) made on misses |
| `refresh_found` | Misses answered by those reads: teams created by other code during the phase |
| `failed` | `ensure_team` calls that failed (the record gets no team; see the WARNING line) |

There are four labels per weekly run: `sigpesq_projects`,
`sigpesq_advisorships`, `lattes_projects` and `lattes_advisorships`.

In `lattes_projects` and `lattes_advisorships`, every CV also logs its duration
at INFO. INFO is used because `dgp_cnpq_lib` resets the loguru level to INFO, so
DEBUG never reaches the weekly log:

```text
Lattes lattes_advisorships CV 214/435 lattes_id=1854684270507362 took 1.8s
```

Spec 016 adds two more summary lines. Each loader logs one person-matching line
(`sigpesq_projects`, `sigpesq_advisorships`, `lattes_projects`,
`lattes_advisorships`), and each Lattes phase logs one researcher-resolution
line:

```text
Person matching [lattes_projects]: email=0 canonical=11427 exact=190 normalised=7 invariant=49 fuzzy=86 strict_rejected=177 created=3504 create_failed=0
Researcher resolution [lattes_projects]: lookups=1504 tier200=0 tier150=476 tier100=52 tier90=9 unresolved=967
```

| Counter | Meaning |
|---|---|
| `email` / `canonical` / `exact` / `normalised` / `invariant` / `fuzzy` | Persons found at each matching step, in that order |
| `strict_rejected` | Fuzzy candidates refused because the caller asked for an exact match (score below 100) |
| `created` / `create_failed` | Persons created because nothing matched, and creations that raised an error |
| `lookups` / `tier200`..`tier90` / `unresolved` | Researcher name resolutions, and which score tier the winner reached (identification, exact name, normalised name, particle-invariant name) |

`lattes_advisorships` resolves the CV owner by Lattes ID, not by name, so its
researcher-resolution line shows zeros.

To check that per-CV cost stays flat (SC-003 in
`specs/015-team-lookup-index/spec.md`), compare the mean of the first and the
last 50 such lines of a phase. The ratio should stay at or below 1.5.

### CNPq concurrency (spec 017)

The CNPq phase fetches group pages concurrently and writes them one at a time.
SQLite allows a single writer, so every database write happens on the flow
thread, in the original group order.

| Variable | Default | Meaning |
|---|---|---|
| `HORIZON_CNPQ_WORKERS` | `4` | Maximum simultaneous page fetches. `1` fetches sequentially. Invalid values fall back to 4 with a warning. |

A group whose page returns no data is retried up to 3 times, waiting about 30 s
and then 90 s, with the wait taken outside the fetch slots. If 4 failures happen
within 60 s, the number of simultaneous fetches is halved (never below 1). It
climbs back one step after 120 s without failures. Those changes are logged as
`CNPq fetch: failures clustering, concurrency 4 → 2` and
`CNPq fetch: portal calm, concurrency 2 → 3`.

At the end of the phase:

```text
CNPq fetch: workers=4 fetched=350 retries=0 failed_after_retries=0 concurrency_reductions=0 researcher_index_loaded=525 researcher_hits=3772 researcher_created=6160
```

| Counter | Meaning |
|---|---|
| `fetched` / `failed_after_retries` | Groups with data, and groups still without data after every attempt. The latter are reported as `cnpq_group_sync_failed`. |
| `retries` | Extra attempts beyond the first, summed over all groups |
| `concurrency_reductions` | How many times a failure burst halved the concurrency |
| `researcher_index_loaded` / `researcher_hits` / `researcher_created` | Researchers loaded once for the phase, members matched to them, and researchers created during the phase |

## Persistent database and unchanged documents (spec 021)

Since spec 021 the database persists between runs. `make weekly-flows` no
longer resets it: it depends on `make db-ensure`, which creates
`db/horizon.db` (the path comes from `DATABASE_URL`) only when the file does
not exist, and otherwise only applies the pending ETL migrations. A fresh
machine or CI runner therefore still starts from an empty database. To rebuild
on purpose, use `make full-refresh` (or `make db-reset` followed by the
flows); both keep the horizon id history.

Every per-document phase works one source document at a time: a Lattes CV
(`lattes_projects`, `lattes_advisorships`), a CNPq group page (`cnpq_group`),
a SigPesq report row (`sigpesq_group`, `sigpesq_project`,
`sigpesq_advisorship`). The enrichment phase (`enrich_projects`) is not part
of this. Each document ends in one of these outcomes:

| Outcome | Meaning |
|---|---|
| processed | New or changed content (or a person or initiative it resolved by name may now resolve differently). Written in one transaction with its state; the items it no longer carries are deleted when no other document needs them. |
| skipped | Same content hash, same `HORIZON_RULE_VERSION`, and every name it resolved still resolves the same way. Nothing is written. |
| failed | `download` (no JSON for a listed Lattes id, or a CNPq page that could not be fetched), `unparsable` (the file does not load), `unidentified` (a `Nome-nao-identificado` CV or no Lattes id in the file name), `total_loss` (a readable document that had items now has none), `partial` (a section or row failed). The document is rolled back whole; its stored data and processing state stay as they were, and it is tried again on the next run. |

Each phase logs one line, for example
`documents lattes_projects: processed=3 skipped=432 failed=27 (unidentified=27) inactive=0 reactivated=0 deleted_items=5`.

A document absent from its source's complete listing becomes **inactive**:
its data is kept and still exported, and `source_document_states_canonical.json`
(in `exports_canonical.zip`) lists it as `inactive`. The listings are
`data/lattes_run/lattes.list` for Lattes, the SigPesq reports, and, for CNPq,
the groups active in the SigPesq groups report of the same weekly. A missing,
empty or filtered listing (a campus filter, a standalone CNPq run) changes no
status. A document listed again becomes active.

**When to bump `HORIZON_RULE_VERSION`** (`src/core/logic/horizon_identity.py`):
on any change to a parser, mapping strategy or loader that alters what an
unchanged document produces, besides the key, hash and id rules of spec 020.
Unchanged documents are skipped, so without the bump such a change would
reach only the documents that change for other reasons. A database recorded
with another version is rebuilt once by the weekly, keeping the id history.

## Persistent database in GitHub Actions (spec 022)

The weekly workflow (`.github/workflows/weekly-etl.yml`) keeps the database
between runs through its own artifact. Before `make weekly-flows`, the step
"Restore previous weekly run" (`make restore-weekly`,
`src/scripts/restore_weekly_artifact.py`) looks for the newest successful
weekly run of the **same branch** whose `weekly-etl-artifacts` artifact has
not expired. It puts back three items from it:

- `db/horizon.db`, only if `PRAGMA quick_check` is `ok`;
- `data/raw`;
- `cache/`, the Lattes HTML cache.

`make db-ensure` then migrates the restored database, or creates one when none
was placed, and the run skips the unchanged documents as a local kept run does
(spec 021).

- **Never a failed run.** These cases all end as a rebuild with the reason in
  the log and in the job summary, and the step has `continue-on-error`:
  - no successful run (the first run of a branch);
  - every artifact expired;
  - a download error;
  - a damaged database.
- **Retention**: 90 days, so about twelve failed weeklies in a row still leave
  a database to restore.
- **Force a rebuild**: dispatch the workflow with `fresh_database: true`.
  Scheduled runs always restore.
- **Where the database came from**: the job summary ("Restored from run …" or
  "Rebuilt from scratch: …") and `data/reports/restore_outcome.json`, which
  the artifact also carries.
- **What is not restored**: `data/exports`, `data/reports` and
  `data/lattes_json` are produced again by every run. The SigPesq reports in
  `data/raw/sigpesq/` are restored but still cleared before their download.
- **Compression**: the step that zips files over 10 MB before the upload
  skips `data/raw`. For older artifacts, the restore unpacks a zip whose only
  member has its own name.
- CI databases are only written with the CI `HORIZON_PII_HMAC_KEY`. To test
  the restore locally, run it on a downloaded artifact into a scratch folder,
  never into the repository's `db/horizon.db`:
  `python -m src.scripts.restore_weekly_artifact --from-dir <artifact> --target <scratch>`.

## Rotating raw downloads (spec 023)

Lattes curricula and CNPq group pages are kept between runs, in `cache/` and
`data/raw/cnpq/`; spec 022 restores both folders in CI. Each run downloads:

- the items it has no copy of;
- the share of stored items downloaded longest ago (one quarter by default).
  With the default, every curriculum and page is downloaded again about every
  four runs.

Every other item is processed from its stored copy, which is skipped when
unchanged (spec 021).

- **Download dates**:
  - Lattes: `data/raw/lattes/download_manifest.json` (`lattes_id -> date`);
  - CNPq: inside each `data/raw/cnpq/<group id>.json` (`downloaded_at`, with
    the page under `page`).
- **A copy is replaced only by a successful download.** A failed refresh
  keeps the cached curriculum. A CNPq page that fails to download is
  processed from its stored copy, and with the portal down the run still
  completes with every stored group.
- **Access check pages**: when the portal limits access, it serves its
  reCAPTCHA page instead of the data. The API client raises an access check
  error for it (HTML instead of JSON/XML), and a stored file must be a complete
  bundle of that curriculum (`is_curriculum_bundle`). The download rejects such
  a page:
  - a refresh keeps the cached copy;
  - a new curriculum is not cached, and is tried again on the next run.

  The captcha is never answered or bypassed.
- **Unidentified curricula**: a cached curriculum that still turns out
  "Nome-nao-identificado" loses its download date after the
  `lattes_projects` phase. It is then the oldest item of the next rotation,
  and is downloaded again on the next run, within the share.
- **Provenance**: every document records the date of the download its data
  comes from (`downloaded_at`). The states export
  `source_document_states_canonical.json` publishes it. SigPesq rows date
  from their report, which is downloaded whole every run.
- **Log line**, one per source:
  `downloads cnpq: new=… refreshed=… reused=… failed=… reused_after_failure=…`.
  The same counts are in `data/reports/source_document_states_report.json`.
- **Tuning**:
  - `HORIZON_REFRESH_SHARE` (`make weekly-flows REFRESH_SHARE=0.5`) sets the
    share, between 0 and 1;
  - `HORIZON_FULL_REFRESH=1` (`FULL_REFRESH=1`) downloads everything again;
  - in CI, the `refresh_share` and `full_refresh` dispatch inputs do the same.
  A campus-filtered CNPq run never does a full refresh.
- **First run after this spec**: every CNPq page is downloaded once (none is
  stored yet). The cached curricula have no date, so they count as the oldest
  and are dated a quarter at a time, in four runs.

### Giving a portal up (spec 024)

A portal that blocks or stops answering is given up for the rest of the run,
and the run finishes from the stored copies above.

- **CNPq**: the downloads stop after 8 failed attempts in a row with no
  success between them, or after 45 min of downloads. An attempt already
  includes the CNPq library's 3 tries, about 95 s when the portal hangs.
  - No attempt or retry starts after the stop, and the back-off waits end at
    once.
  - The attempts in flight end within the library's timeouts.
  - Every group left is processed from its stored page, with its original
    date. A group with no stored page is a failed download, as before.
- **Lattes**: the downloads stop after 5 requests in a row that failed or
  returned the access check page. New and refreshed curricula share one
  count.
  - The curricula not requested keep their cached copy and date, so the next
    rotation takes them first.
  - A new curriculum not requested is new again on the next run.
- **Report**: `portal given up: <source> reason=…` in the log, and `stopped=N`
  on the `downloads` line. The entry also goes to
  `data/reports/portal_stops.json`, which is cleared at the start of each
  weekly. The weekly summary and its Telegram message add one `⚠` line per
  source given up. A stop never changes a phase's exit code.
- **Tuning**: a blank value means the default, and 0 turns that rule off.

  | Variable | Make | Dispatch input | Default |
  |---|---|---|---|
  | `HORIZON_PORTAL_EARLY_STOP` (`0` = off) | `EARLY_STOP` | `early_stop` | on |
  | `HORIZON_CNPQ_STOP_AFTER_FAILURES` | `CNPQ_STOP_AFTER` | `cnpq_stop_after` | 8 |
  | `HORIZON_CNPQ_DOWNLOAD_BUDGET_MIN` | `CNPQ_BUDGET_MIN` | `cnpq_budget_min` | 45 |
  | `HORIZON_LATTES_STOP_AFTER_FAILURES` | `LATTES_STOP_AFTER` | `lattes_stop_after` | 5 |

  The Make variables work for `weekly-flows`, `sync-cnpq` and
  `ingest-lattes-download`.

## Fields written by several documents (branch 030)

One project can be listed in the CV of each participant, in a SigPesq row and
in its PDF. One fellowship can be shared by many workplans. Each document now
records what it says about the shared fields as a claim, in
`source_field_claims`:
- for initiatives and advisorships: status, description, start date and end
  date;
- for advisorships, also whether it was cancelled (only SigPesq says it; when
  a workplan changes student, the newest row, the highest Id, decides);
- for fellowships: the value.

At the end of each document, inside its transaction, the winner of each field
is picked from the claims of every document. The rule is
`src/core/logic/field_merge.py`:
1. an empty value never wins (blank, status `Unknown`, value 0);
2. the most recent document wins. A Lattes CV is dated by its last update
   (`informacoes_pessoais.atualizacao_cv`). SigPesq rows and PDFs are undated,
   so a dated CV beats them;
3. then the source order Lattes > SigPesq > CNPq;
4. then a fixed tie: the lowest Lattes id, the highest SigPesq Id, a report row
   before the PDF of the same project.

The claims of documents that a run does not reprocess stay stored. So an
incremental run gives the same values as a rebuild (TD-028).

A document resolves only the fields it claims. A project PDF claims only the
description, so it leaves alone the dates and status that
`recalculate_parent_projects` derives for a parent project from its children.

Each writing phase logs one line:

```
field merge lattes_projects: fields=… by_date=… by_source=… by_tiebreak=… collisions_resolved=… collisions_reported=…
```

A project whose title is the name of an advisorship keeps the title. The
advisorship is renamed to the disambiguated title a rebuild gives it, and a
`title collision` warning names both (TD-029).

The rule version is 2. A database kept from version 1 is rebuilt once.

## LinkedIn links from a local list (branch 037)

No collected source carries a LinkedIn link, so the link comes from a list the
maintainer keeps on their own machine:

`data/linkedin_run/linkedin.list`, UTF-8, one person per line, the profile
link, a comma, the full name:

```text
# comment
https://www.linkedin.com/in/maria-silva,Maria da Silva
```

The file is under `data/`, so it is never versioned, and the ETL only reads
it: it never creates or changes it and reads nothing outside the repository.
Any person the ETL stores may be listed (alumni first).

The weekly phase `linkedin_links` (`app.py linkedin_links`) runs after
`consolidate_duplicates` and before `assign_horizon_ids` and
`export_canonical`. It is not critical. For each line:

| Outcome | When | Result |
|---|---|---|
| stored | the name equals the name of exactly one person, ignoring case, accents and spaces | the link is stored in the form `https://www.linkedin.com/in/<profile>` |
| not found | no person has that name | nothing stored, no person created |
| several persons | two or more persons have that name | nothing stored on any of them |
| conflict | the name is on lines with different links, or the link is on lines of different names | nothing stored for the names involved |
| invalid | no comma, no name, or a link that is not a LinkedIn profile address | ignored |

The stored links are made equal to the usable lines: a changed link replaces
the old one and a person whose line is gone loses the link. Two cases change
nothing: no list file (GitHub Actions never has it), and a list with no usable
line, which is taken for a mistake. Reading the same list again writes
nothing. When two duplicate persons are merged, the link stays with the one
that remains.

The links live in the ETL-owned table `person_linkedin_links`
(migration 0015). The export adds `linkedin_url` to every person entry
(`researchers_canonical.json` and the classification files built from it,
`students_canonical.json` included): the link, or `null`. No permanent id and
no identity rule depends on it.

The phase logs one line, for example
`linkedin links: lines 182, stored 148 (added 0, changed 0, removed 0), not found 34, several persons 0, conflicts 0, invalid 0`,
then one line per unused line with the name and the reason, and writes
`data/reports/linkedin_links_report.json`.

## Parquet export archive (branch 038)

- **Weekly phase** `parquet_archive`, right after `zip_exports`, not critical,
  900 s. It runs only when `zip_exports` built the JSON archive in the same
  run; otherwise it is recorded as skipped with
  `phase 'parquet_archive' skipped: zip_exports did not build the archive`.
- **What it does**: reads the top-level members of
  `data/exports/exports_canonical.zip` and writes
  `data/exports/exports_parquet.zip` in the Parquet layout
  (`docs/outputs-and-artifacts.md`), with the JSON archive's manifest, and the
  report `data/reports/parquet_archive_report.json`. A failure keeps the
  previous Parquet archive and logs
  `exports_parquet.zip is now from an earlier run than exports_canonical.zip`.
- **Commands**: `make parquet-archive` (uses `OUTPUT_DIR`) or
  `python app.py parquet_archive [output_dir]`. `python app.py all` and
  `export_canonical_data_flow` with its default `zip_exports=True` (the unified
  pipeline) build it right after the JSON archive, never failing on it.
- **Manual conversion of a folder** (loose files, same layout):
  `python -m src.scripts.export_parquet --src DIR --dst DIR`.
- **Publishing**: the weekly workflow step "Commit the export archives if
  changed" checks each archive with `src.scripts.check_publishable_archive`
  and commits both in one commit
  (`chore(exports): update the export archives from weekly run <date>`).

## SQLite connection settings (spec 018)

`libbase` commits after every record it adds, so a Lattes phase issues
~180 000 commits for 435 curricula. In SQLite's default rollback-journal mode
each commit waits for the disk (~3.6 ms on NVMe). That was 63% of
`lattes_projects` and 34% of `lattes_advisorships`.

Every process started through `app.py` therefore sets, on each new SQLite
connection, `journal_mode=WAL` and `synchronous=NORMAL`
(`src/adapters/database/sqlite_settings.py`, installed next to the LGPD session
hook). A commit then only appends to `db/horizon.db-wal`; the disk is forced at
checkpoints. The listener sits on the SQLAlchemy `Engine` class, so it reaches
the engines that `eo_lib` and `research_domain` create. It does nothing for
PostgreSQL or in-memory databases.

A power loss can roll back the last transactions; it cannot corrupt the file.
Each source document is committed in one transaction (spec 021), so a lost
transaction is a whole document without a processing state: the next run
processes it again.

| What you may see | Why |
|---|---|
| `db/horizon.db-wal` and `db/horizon.db-shm` during a run | Normal in WAL mode. The `-wal` file holds committed transactions not yet copied into `horizon.db`. |
| `SQLite finalize: {'finalized': True, 'checkpoint': (0, …), 'journal_mode': 'delete'}` at the end of `make weekly-flows` | After the last phase, `run_weekly` copies the log into `horizon.db` and switches the file back to the rollback journal. `db/horizon.db` is then complete on its own, so the CI artifact needs no companion file. |
| `⚠️ SQLite finalize falhou: …` in the Telegram summary | The final step failed, usually because a connection was still open. The data is still in `horizon.db-wal`; the exit code is not affected. |
| `-wal` / `-shm` left after a standalone command (`make sync-cnpq`, `make ingest-lattes-projects`, …) | Only `make weekly-flows` runs the final step. Harmless: the next connection uses them, and `make db-clean` removes them. |

`make db-clean` (and so `make db-reset` and `make full-refresh`) removes
`horizon.db`, `horizon.db-wal` and `horizon.db-shm` together. A stale `-wal`
next to a new database could corrupt it.

## Fluxos legados

Alguns alvos ainda existem para casos especificos:

- `pipeline-serra`
- `sync-cnpq`
- `export`

Esses atalhos sao uteis para execucao parcial, mas nao substituem o `full-refresh` quando a intencao e reconstruir o estado completo.
