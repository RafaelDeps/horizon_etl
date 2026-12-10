# Automacao Semanal

## Workflow

O repositorio possui uma workflow dedicada:

- `.github/workflows/weekly-etl.yml`

## Objetivo

Executar semanalmente um `make weekly-flows`, garantindo:

- banco limpo
- schema recriado
- ingestao das fontes SigPesq, Lattes e CNPq
- download SigPesq com um unico login no portal
- extracao dos documentos de projeto SigPesq (PDF + Mistral) via `extract_project_files`
- exportacao dos dados canonicos, marts e grafo de relacionamentos
- escrita do relatorio `data/reports/weekly_pipeline_run.json`
- publicacao dos artefatos gerados (artifact de 30 dias)
- commit do entregavel curado `exports_canonical.zip` quando ele muda
- notificacao de inicio e conclusao dos flows no grupo Telegram configurado
- notificacao final com resumo do relatorio semanal

## Secrets usados

A workflow depende destes secrets do GitHub:

- `DATABASE_URL`
- `STORAGE_TYPE`
- `SIGPESQ_USERNAME`
- `SIGPESQ_PASSWORD`
- `HORIZON_TELEGRAM_BOT_TOKEN`
- `HORIZON_TELEGRAM_CHAT_ID`
- `HORIZON_SLACK_WEBHOOK_URL` (opcional, spec 040; sem ele o aviso no Slack e
  apenas pulado)

## Origem das credenciais SigPesq

A escolha da origem das credenciais do SigPesq e obrigatoria via
`SIGPESQ_CREDENTIALS_SOURCE` (`infisical` ou `legacy`); ausente ou invalido
aborta a execucao antes de qualquer acesso ao portal.

Esta workflow continua usando os secrets do GitHub, portanto define
explicitamente:

```yaml
env:
  SIGPESQ_CREDENTIALS_SOURCE: legacy
```

Os secrets `SIGPESQ_USERNAME` / `SIGPESQ_PASSWORD` da workflow permanecem a
fonte (modo `legacy`). O modo `infisical` (secrets `sigpesq-user` /
`sigpesq-password` no Infisical) e uma alternativa para execucoes locais/outros
ambientes, nao para esta workflow.

## Parametros manuais

No `workflow_dispatch`, a execucao manual aceita:

- `weekly_campus`: filtro opcional de campus. Em branco processa todos os campi.
- `output_dir`: pasta de saida dos exports. O padrao e `data/exports`.

## Notificacoes Telegram

Cada flow com hook operacional envia uma mensagem ao entrar em execucao e outra
ao finalizar, falhar, cancelar ou crashar. O flow semanal agregado tambem envia
uma mensagem final com:

- quantidade de etapas com sucesso e falha
- deltas de entidades salvas
- totais finais de tabelas
- resumo de duplicidades
- warnings estruturados por fonte
- resumo do tracking, quando disponivel

## Aviso no Slack (spec 040)

A weekly do GitHub Actions avisa um canal do Slack duas vezes, so quando roda
na `main` (inclusive a run agendada), com o nome da branch:

- **ao comecar** (passo "Notify Slack: start", logo depois do checkout): branch,
  se foi `agendada` ou `manual`, e o link da run;
- **ao terminar** (passo "Notify Slack: end", sempre o ultimo, roda mesmo depois
  de falha ou cancelamento): o resultado, a branch, o tempo total e o link da
  run. O resultado e um destes:
  - `passou`: mostra o commit dos zips (hash curto com link) ou "nao mudaram";
  - `passou com avisos`: igual, mais as fases nao criticas que falharam;
  - `falhou`: o primeiro passo que falhou e, se foi "Run weekly flows", as
    fases criticas que falharam;
  - `cancelada`.

As mensagens nao citam ninguem nem mostram totais de dados. Runs locais
(`make weekly-flows`) nao avisam. O Telegram continua igual.

Desde a spec 041, runs em qualquer outra branch (as branches de spec usadas
para validar) nao mandam nada: os dois passos so escrevem no log
`::notice::Slack pulado: a branch <nome> não é a main.` e a run termina com o
mesmo resultado. Assim as varias runs de validacao nao incomodam o canal. A
branch que avisa e a constante `NOTIFY_BRANCH` de `src/scripts/notify_slack.py`.

As fases vem de `data/reports/weekly_phase_summary.json`, que a weekly grava
ao final; o passo que falhou vem da API do GitHub da propria run.

### Como configurar

1. Em https://api.slack.com/apps, criar um app (**Create New App** → **From
   scratch** → **Pick features**) com o escopo `incoming-webhook`.
2. Em **Incoming Webhooks**, clicar em **Add New Webhook to Workspace** e
   escolher o canal. O webhook posta so nesse canal; para trocar de canal, criar
   outro webhook e trocar o secret.
3. Salvar a Webhook URL como secret `HORIZON_SLACK_WEBHOOK_URL` em **Settings →
   Secrets and variables → Actions**.

A URL e uma credencial: o script `src/scripts/notify_slack.py` nunca a
imprime, e os dois passos do aviso tem `continue-on-error`. Sem o secret, ou
com o Slack fora do ar, a run so mostra um `::warning::` e termina com o mesmo
resultado que teria sem o aviso.

## Curadoria do research_hub (spec 046)

O research_hub (aplicativo de curadoria da org) pode corrigir dados do Horizon
de forma que a correcao vale em toda weekly seguinte, inclusive quando o banco
e recriado. A correcao nao e feita no zip exportado: ela vira uma operacao no
arquivo versionado `data/curation/horizon_curations.json`, que so muda por Pull
Request (o research_hub envia; o mantenedor revisa e aceita). Contrato completo:
`specs/046-research-hub-curation/contracts/curation-file.md`.

Toda operacao identifica o registro pelo `horizon_id` (nunca pelo `id`
numerico, que muda quando o banco e recriado) e segue os aliases. Dois tipos:

- `set_field`: corrige um campo, acima de todas as fontes (Lattes, SigPesq,
  CNPq). Campos aceitos: campus do pesquisador, do grupo de pesquisa e da
  iniciativa (valor = `horizon_id` do campus, ex.: `campus:vitoria`); nome da
  pessoa; status da iniciativa (um dos status que a rodada ja usa); nome da
  organizacao. O banco guarda o valor da fonte; a correcao e aplicada na
  exportacao (passo `apply_curation_overlay_task`, antes do mart de orientacoes
  e dos grafos), em todo lugar do export onde o registro aparece. Corrigir um
  nome nao muda o `horizon_id`.
- `merge`: junta registros de pessoa, organizacao ou grupo de pesquisa. A fase
  `apply_curation` (depois de `linkedin_links`, antes de `assign_horizon_ids`)
  move todos os vinculos para o registro escolhido pelo curador, que mantem o
  seu `horizon_id`; os ids dos outros viram alias com motivo `merge`.
  Desde a spec 047, a fusao vale ja na ingestao: as fases de ingestao (SigPesq,
  CNPq, Lattes e enriquecimento) consultam o "desvio de curadoria" antes de
  criar uma pessoa, organizacao ou grupo, e um nome ja fundido cai direto no
  registro mantido, sem ser recriado. Por isso, da segunda rodada em diante a
  fusao sai como `already_matched` e nada e escrito. Cada fase mostra no log
  `curation redirect [fase]: person entries=N used=M; ...` (so contagens).

Resultado de cada operacao em toda rodada, no arquivo `curation_report.json`
dentro do `exports_canonical.zip`: `applied`, `already_matched` (a fonte ja
traz o valor, ou a fusao ja foi feita), `conflict` (a fonte mudou depois da
correcao; a correcao continua valendo e o relatorio avisa), `invalid`,
`missing_record` (id desconhecido ou aposentado) e `superseded` (outra
correcao mais nova no mesmo campo). O log da weekly mostra uma linha
`::notice::Curadoria: ...` com as contagens.

Regras importantes:

- Arquivo ausente, invalido ou operacao invalida nunca derrubam a weekly; o
  relatorio diz o motivo.
- Uma operacao com CPF ou telefone (em qualquer valor ou no motivo) e recusada,
  e o valor nunca aparece em log nem relatorio. O arquivo e publico.
- Tirar um `set_field` do arquivo faz o campo voltar ao valor da fonte na
  rodada seguinte. Tirar um `merge` do arquivo desfaz a fusao (spec 047): se
  alguma fonte ainda traz o registro, ele volta a existir com o `horizon_id`
  antigo, que deixa de ser alias; se nenhuma fonte o traz, o id antigo continua
  alias do registro mantido.
- O `id` numerico do export continua mudando quando o banco e recriado; use o
  `horizon_id`.

## Artefatos publicados

Artifact do GitHub Actions (retencao de 30 dias):

- `data/` (exceto `data/exports/exports_canonical.zip`)
- `db/horizon.db`

Commit no repositorio (entregavel curado, quando muda):

- `data/exports/exports_canonical.zip`

## Politica de versionamento dos artefatos

Os artefatos gerados por `make weekly-flows` sao, em geral, saida operacional da
execucao: eles devem ser publicados pelo GitHub Actions como artifacts, nao
commitados automaticamente no repositorio.

A excecao e o entregavel curado `data/exports/exports_canonical.zip`. A workflow
semanal o commita (autor `github-actions[bot]`) e faz push **quando o conteudo
mudou**, de modo que git e a fonte sempre-atual do dataset. Ele nao e publicado
como artifact. Detalhes da mudanca: `specs/003-workflow-ci-zip-exports/`.

O commit so roda quando as fases semanais terminam com sucesso (`if: success()`),
entao um arquivo parcial de run falho nunca e publicado. Para permitir o push, a
workflow declara `permissions: contents: write`; se o branch for protegido contra
o bot, o push e rejeitado e o run sinaliza o erro.

Use commits em `data/exports/` ou `data/reports/` somente quando houver uma
decisao explicita de versionar um snapshot curado para documentacao, auditoria
ou reproducao de um caso. O banco `db/horizon.db`, arquivos `.env`, logs e
configuracoes locais como `lattes.config` continuam sendo artefatos de runtime.

## Observacoes operacionais

- O job cria sua propria `.venv` apenas para a execucao
- `.venv` e arquivos `.env` nao sao publicados como artifact
- A automacao instala Chromium do Playwright porque o `sigpesq-agent` depende dele
- O download Lattes (spec 043) usa a API publica do CNPq por HTTP e nao abre
  navegador; so o agente do SigPesq usa o Chromium do Playwright, e o workflow
  nao instala nenhum outro navegador (spec 039: o Chromium via apt/snap foi
  removido porque nada o usava e uma queda da Snap Store parava a weekly)
- Os curriculos Lattes ficam em `cache/lattes_api/<id>` (um JSON por
  curriculo), dentro do estado salvo entre execucoes. Se nenhum download der
  certo, a fase `lattes_download` termina com saida 1 (falha nao critica: as
  fases seguintes usam as copias guardadas e a weekly continua)
- O prefetch paralelo do cache Lattes usa 3 workers por padrao; ajuste com
  `HORIZON_LATTES_DOWNLOAD_WORKERS` ou desative com `HORIZON_LATTES_PREFETCH=0`
- O agendamento roda aos sabados, 06:00 UTC, pelo cron `0 6 * * 6`
