# Produção pelo Google Cloud Shell — coletor + agendador

Para o dono do projeto `nivon-data`, executar no [Cloud Shell](https://shell.cloud.google.com/?project=nivon-data).
Todos os scripts são idempotentes: podem ser rodados de novo sem recriar nada. Nenhum deles concede Owner/Editor nem torna recurso público.

Nada aqui pede que você cole segredo no terminal visível: o passo 3 lê os valores sem eco.

## 0. Projeto e clone

```bash
gcloud config set project nivon-data
cd ~ && (test -d NIVON || git clone https://github.com/brunocapellari-dotcom/NIVON.git)
cd ~/NIVON && git fetch origin && git checkout feat/refatoracao-arquitetura-nivon && git pull --ff-only
git status --short   # precisa sair vazio: o deploy recusa árvore com alterações locais
```

Depois do merge na `main`, troque `feat/refatoracao-arquitetura-nivon` por `main`.

## 1. Alerta de orçamento de R$ 1,00

```bash
CONTA=$(gcloud billing projects describe nivon-data --format='value(billingAccountName)' | cut -d/ -f2)
gcloud billing accounts describe "$CONTA" --format='value(currencyCode)'   # deve mostrar BRL
gcloud services enable billingbudgets.googleapis.com --project=nivon-data
gcloud billing budgets list --billing-account="$CONTA" --format='value(displayName)' | grep -qx 'NIVON R$1' ||
gcloud billing budgets create --billing-account="$CONTA" --display-name='NIVON R$1' \
  --budget-amount=1.00BRL --filter-projects=projects/nivon-data \
  --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0 \
  --threshold-rule=percent=1.0,basis=forecasted-spend
```

Se a moeda da conta não for BRL, troque `1.00BRL` pelo valor equivalente na moeda mostrada (o Google recusa moeda diferente da conta). O orçamento **avisa** por e-mail aos administradores de faturamento; ele não desliga nada.

## 2. Preparação única (APIs, SA com permissões mínimas, tabelas)

```bash
bash scripts/preparar_coletor_gcp.sh
```

Cria, se faltar:
- repositório Docker `nivon`, com limpeza que mantém as 3 últimas imagens;
- SA `nivon-coletor-de-dados`, com `bigquery.jobUser` no projeto, `dataEditor` só em `nivon_core` e `nivon_raw`, e `objectAdmin` só no bucket `nivon-data-raw-2026`;
- as tabelas `saude_fontes`, `ptax_quotes`, `agro_fonte_stage`, `nivon_observacoes` e `agro_publicacoes_staging`;
- os datasets `nivon_silver`, `nivon_gold` e `nivon_ia`, com as tabelas do boletim e da Feature Store. A SA **não** recebe escrita nesses três datasets por enquanto.

## 3. Segredos (ANA e USDA) no Secret Manager

```bash
bash scripts/preparar_segredos_coletor.sh
```

O script pede `NIVON_ANA_IDENTIFICADOR`, `NIVON_ANA_SENHA` e `AGROBR_USDA_API_KEY`, que são os mesmos valores dos secrets do GitHub, e `NIVON_NASS_API_KEY` (chave gratuita do NASS QuickStats, em https://quickstats.nass.usda.gov/api, para o Crop Progress). O deploy testa cada chave na própria API antes de montar no job (o valor nunca aparece). Chave recusada não é montada: Export Sales e WASDE passam a usar a `DEMO_KEY` pública do api.data.gov, com menos pedidos, e o Crop Progress fica de fora até haver chave válida do NASS. Desde 04/12/2026 a ANA vem da telemetria pública (sem login): os segredos da ANA não são mais usados pelo coletor. A digitação não aparece na tela. Enter vazio mantém o valor atual. Só a SA do coletor recebe acesso de leitura, segredo por segredo.

## 4. Deploy do coletor e do Cloud Scheduler

```bash
NIVON_COLETOR_ARTIFACT_REPO=nivon \
NIVON_COLETOR_SA=nivon-coletor-de-dados@nivon-data.iam.gserviceaccount.com \
bash scripts/deploy_coletor_job.sh
```

O script:
- gera a imagem no Cloud Build, com o commit atual como tag;
- publica o Cloud Run Job `nivon-coletor` (1 CPU, 1 GiB, sem novas tentativas, limite de 50 min);
- cria ou atualiza o agendador `nivon-coletor-horario` com `15 6,8,9,17,23 * * *` UTC, ou seja, 03h15, 05h15, 06h15, 14h15 e 20h15 em Brasília.

- publica o Cloud Run Job `nivon-boletim` (mesma imagem e mesma SA, 512 MiB, limite de 10 min) e o agendador `nivon-boletim-diario` com `40 9 * * *` UTC, ou seja, **06h40 em Brasília**, todos os dias.

As três primeiras janelas terminam antes do corte das 06h30 do boletim. Cada execução roda apenas as fontes vencidas (intervalo de cada uma em `src/nivon/carga/registro_fontes.py`): ptax, conab, antt_ferrovia e os adaptadores do boletim (mercado, b3, noticias, clima, portos, secex, anp, usda, bcb, cepea, imea, conab_boletim, antt_boletim, argentina, brent_eia, anec, noticias_agricolas e ana_telemetria).

## 5. Primeira execução e verificação

```bash
gcloud run jobs execute nivon-coletor --region=southamerica-east1 --wait
bq query --use_legacy_sql=false --location=southamerica-east1 '
SELECT fonte, status, etapa_falha, codigo_saida, ROUND(duracao_s,1) AS s, revisao, inicio
FROM `nivon-data.nivon_core.saude_fontes`
WHERE DATE(inicio) >= DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY)
ORDER BY inicio DESC, fonte'
bq query --use_legacy_sql=false --location=southamerica-east1 '
SELECT fonte, serie, MAX(data_referencia) AS ultima_ref, COUNT(*) AS linhas
FROM `nivon-data.nivon_raw.nivon_observacoes`
WHERE data_referencia >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)
GROUP BY fonte, serie ORDER BY fonte, serie'
gcloud scheduler jobs describe nivon-coletor-horario --location=southamerica-east1 --format='value(state,schedule,timeZone)'
```

Um `status = FALHA` em `saude_fontes` mostra a etapa e o código de saída, sem expor credencial. Os logs completos ficam em:

```bash
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="nivon-coletor"' \
  --limit=50 --freshness=1d --format='value(timestamp,textPayload)'
```

Uma execução `OK` **não** prova que o dado está fresco. O frescor de cada série é a última `data_referencia` da segunda consulta.

## 5b. Ver o boletim

O job grava no bucket privado (nada público) **um relatório por módulo do dia** (Resumo de Mercado, Nível dos Rios, Clima, Portos, Fretes, Safra...):
- `gs://nivon-data-raw-2026/boletim/ultimo.html`: índice da edição mais recente, com o link de cada relatório;
- `gs://nivon-data-raw-2026/boletim/<relatorio>.html` (ex.: `mercado.html`, `hidrologia.html`): a versão mais recente de cada relatório;
- `gs://nivon-data-raw-2026/boletim/AAAA-MM-DD/<relatorio>.html`, o índice `AAAA-MM-DD.html` e o texto `AAAA-MM-DD.txt`: histórico.

No navegador, logado com a conta dona do projeto: https://storage.cloud.google.com/nivon-data-raw-2026/boletim/ultimo.html

**PDF de distribuição.** Cada relatório sai também em PDF (`boletim/<relatorio>.pdf`, e o boletim completo em `boletim/ultimo.pdf` e `boletim/AAAA-MM-DD.pdf`), com cabeçalho NIVON, nome do relatório e data de divulgação, numeração de páginas, e **sem** notas de fonte, avisos operacionais, versão, rodapé técnico ou marca de uso interno. O HTML continua com essas informações para conferência. O PDF é gerado sem acesso à rede (WeasyPrint com busca de recursos bloqueada). Se o PDF falhar, o HTML é gravado mesmo assim e a execução fica como FALHA em `saude_fontes`.

Boletim completo em PDF: https://storage.cloud.google.com/nivon-data-raw-2026/boletim/ultimo.pdf

**Rodada completa num comando só** (implanta, coleta as fontes novas, carrega o histórico que ainda faltar, gera todos os relatórios em HTML e PDF, baixa os PDFs e confere o BigQuery). Para na primeira falha, mostrando o motivo:

```bash
cd ~/NIVON && git fetch -q origin && git reset -q --hard origin/feat/refatoracao-arquitetura-nivon && bash scripts/rodada_cloud_shell.sh
```

`bash scripts/rodada_cloud_shell.sh --sem-historico` pula a carga histórica. Os PDFs ficam em `~/NIVON_relatorios/AAAA-MM-DD/` no Cloud Shell, e o boletim completo é oferecido para download no navegador.

Para gerar na hora, sem esperar as 06h40, e ler no terminal:

```bash
gcloud run jobs execute nivon-boletim --region=southamerica-east1 --wait
gcloud storage cat "gs://nivon-data-raw-2026/boletim/$(TZ=America/Sao_Paulo date +%F).txt"
```

**Teste de todos os relatórios** (qualquer dia da semana, sem mexer no boletim do dia nem em `saude_fontes`): grava em `boletim/teste/` com aviso "Edição de TESTE".

```bash
gcloud run jobs execute nivon-boletim --region=southamerica-east1 --wait --args=-m,nivon.carga.edicao_boletim,--todos-modulos
```

Abrir: https://storage.cloud.google.com/nivon-data-raw-2026/boletim/teste/ultimo.html

Em sábado, domingo ou feriado o job grava de novo a edição do último dia útil, marcada como repetição, com os dados mais recentes. O status de cada geração aparece em `saude_fontes` com `fonte = 'boletim'`. A entrega por e-mail ou mensagem entra quando o canal for escolhido.

## 5c. Carga histórica (uma vez; médias de anos e treino da IA)

O mesmo job `nivon-coletor`, numa execução avulsa com variáveis só daquela execução (o agendamento não muda). Com `NIVON_HISTORICO_DESDE` o coletor ignora o intervalo da fonte e exige a lista de fontes. `NIVON_HISTORICO_ATE` evita regravar dias já coletados ao vivo.

| Fonte | Desde | O que vem |
|---|---|---|
| `secex` | 1997 | exportação mensal por produto (t, US$) |
| `bcb` | 1994 (Selic 1999) | PTAX diária e meta Selic |
| `clima` | 2015 | chuva acumulada 7/15 dias e umidade do solo por cidade (reanálise ERA5; ~1 min por ano) |
| `anp` | 2023 | diesel S-10/S-500 semanal por UF (rodar um ano por execução: arquivos grandes) |
| `usda` | 2000 | Export Sales semanais por safra e WASDE/PSD; exige a chave `AGROBR_USDA_API_KEY`; blocos de ~6 anos |
| `porto_santos` | 2010 | Mensário de Santos: movimento mensal por mercadoria (PDF ~3 MB/mês; blocos de ~3 anos, o RAW é dividido em lotes automaticamente) |
| `porto_paranagua` | 2012 | Portos do Paraná: resumo mensal por mercadoria (PDFs pequenos; blocos de ~5 anos) |

```bash
H() { gcloud run jobs execute nivon-coletor --region=southamerica-east1 --wait \
  --update-env-vars="^@^NIVON_COLETOR_FONTES=$1@NIVON_HISTORICO_DESDE=$2@NIVON_HISTORICO_ATE=$3"; }
H secex,bcb 2000-01-01 2026-11-30 && H clima 2015-01-01 2026-11-30 && \
for a in 2023 2024 2025; do H anp $a-01-01 $a-12-31; done && H anp 2026-01-01 2026-10-31 && \
for b in 2010:2012 2013:2015 2016:2018 2019:2021 2022:2024; do H porto_santos ${b%:*}-01-01 ${b#*:}-12-31; done && \
H porto_santos 2025-01-01 2026-11-30 && \
H porto_paranagua 2012-01-01 2016-12-31 && H porto_paranagua 2017-01-01 2021-12-31 && \
H porto_paranagua 2022-01-01 2026-11-30
```

`conab_logistico` (Boletim Logístico) também não: a coleta diária pega a edição nova e o histórico de fretes da Conab já vem do Frete.txt (`conab_dados`).

`conab_dados` não precisa de carga histórica: cada arquivo da Conab já traz a série inteira (fretes desde 2014, série de safra desde 1976/77).

Sem dados históricos públicos utilizáveis (acumulam a partir da coleta diária): IMEA (a API só expõe a última cotação), B3 ajustes (consulta histórica só pelo site, sem arquivo aberto), CEPEA, ANEC (o site novo só tem 2026; o ano anterior no PDF é imagem), line-up dos portos e notícias. ANA: série consistida diária vem da HidroWeb (adaptador próprio, pendente).

## 6. Opcional: conferir o WIF do GitHub (somente leitura)

```bash
bash scripts/verificar_wif_github.sh
```

Imprime `WIF_ESCOPO_REPO_E_MAIN_OK` se o provedor `github-actions` só aceita este repositório na `main`. Se não aceitar, o script para sem alterar nada. As variáveis que ele imprime são as usadas pelo workflow `auditoria-gcp-readonly.yml`.

## Parar ou reverter

```bash
gcloud scheduler jobs pause nivon-coletor-horario --location=southamerica-east1    # para o agendamento
gcloud scheduler jobs resume nivon-coletor-horario --location=southamerica-east1   # retoma
```

Para voltar a uma imagem anterior, faça checkout do commit desejado e rode o passo 4 de novo.
