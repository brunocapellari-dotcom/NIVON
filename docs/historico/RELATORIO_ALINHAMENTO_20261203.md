# Relatório de Alinhamento — NIVON (03/12/2026)

Resposta à Diretriz Mestra de 03/12/2026. Este relatório **não altera a `main`**: nada abaixo é executado antes da aprovação do Bruno. As seções 4 a 6 são propostas.

Estado de referência: `main` em `origin/main` de 03/12/2026, já com #347 (especificação do boletim), #348 (Selic + ANA no coletor) e #349 (20 workflows de uso único removidos).

---

## 1. Diagnóstico das falhas dos workflows (execuções agendadas, últimos ~100 runs)

| Workflow | Resultado | Causa exata (log) | Ação proposta |
|---|---|---|---|
| **PTAX — ponte privada Neon → GCP** | falha em todas | `PTAX_PRIVATE_EXPORT_FAILED:HTTP_401`. A credencial do endpoint Neon (`ptaxbridge`) foi recusada. | Remover. A PTAX direta BCB → BigQuery funciona (5/5 sucesso) e já está no coletor Cloud Run. |
| **PTAX direta BCB → BigQuery** | 5/5 sucesso | Aparece no monitor como `SCHEDULE_LAG`: o cron do Actions atrasou. | Vai para o coletor Cloud Run (já registrado). Remover o cron do Actions depois do 1º ciclo verificado no Cloud Run. |
| **Marítimo operacional (6h)** | 11 sucessos, 2 falhas | Falha de 01/12: `{"apto_operacao": false, "estados": {"OK": 1}}` → exit 2. Gravou no BigQuery, mas a regra de aptidão (fontes mínimas: Imbituba + PortWatch) não fechou. No restante, só atraso de cron. | Já está no coletor Cloud Run. No novo escopo, o line-up a coletar é Santos/Paranaguá/Barcarena/Itaqui/Santarém/Rio Grande; Imbituba sai do escopo (→ `experimental/`). |
| **ANTT — RGI consulta mensal** | falha | `FALHA_VALIDACAO_FONTE: "Stream de página excessivo"`. A página da ANTT passou do limite de bytes do validador. | Ajustar o limite com evidência do tamanho real, ou consultar o recurso CKAN direto. Faz parte do módulo mensal (BI TRC/MDF-e). |
| **ANTT — snapshots ferroviários 90 dias** | falha | `coleta_antt --live` → `{"estado":"NAO_VALIDADO","erro":"acesso real ANTT nao validado"}`, exit 2. O gate de acesso real não estava aberto nesse workflow. | Fundir no `antt_ferrovia` do coletor (`--incremental`), que roda com sucesso (2/2 em “ANTT Ferrovia para Google Cloud”). Remover. |
| **ANTT — vigia de revisões** | falha | `ANTT_REVISAO_OU_DIVERGENCIA_EXIGE_AVALIACAO_SEM_CARGA`. É o comportamento esperado: a ANTT revisou dados publicados e o vigia bloqueia carga automática. | Não é bug; precisa de triagem humana. No novo desenho vira alerta de `ops/`, não falha de workflow. |
| **CONAB ingesta Neon** | 5/5 falha | `agrobr ParseError: Página de catálogo sem tabelas (...boletim-da-safra-de-graos?b_start:int=90)`. A paginação do site da Conab mudou e o parser do agrobr (v2.0.0) quebrou. | Desligar (Neon). O CONAB do coletor usa `conab_incremental`, com parser próprio; validar no 1º ciclo Cloud Run. |
| **P0 — Saúde real das fontes** | falha em todas | Por desenho, falha se qualquer fonte P0 tiver problema: `CEPEA, IMEA, MARITIMO_GCP, PTAX_GCP = SCHEDULE_LAG` (cron do Actions atrasado) e `CONAB = EXECUTION_FAILURE`. Mede **runs do Actions**, não o dado. | Reescrever em `ops/` lendo `nivon_core.saude_fontes` + frescor real de `data_referencia` no BigQuery. |
| SGS11, CEPEA-IMEA-CONAB GCP, Coleta recorrente | `skipped` | Gates (`vars.*_APPROVED`) fechados: nunca rodaram. | Remover; substituídos pelo coletor. |

**Causa-raiz comum:** a coleta está espalhada em cerca de 20 crons do GitHub Actions, que atrasam ou descartam execuções neste repositório, cada um com gates e variáveis próprios (48 `vars` distintas). O Cloud Run Job `nivon-coletor` + Cloud Scheduler já existe no código para substituir isso; falta o dono executar o deploy (`scripts/preparar_coletor_gcp.sh` + `scripts/deploy_coletor_job.sh`). A primeira execução real ainda não foi confirmada.

---

## 2. Pontos da diretriz que precisam de decisão antes da refatoração

1. **CBOT/ICE/B3 no boletim externo.** A diretriz lista CBOT, ICE e B3 como “abertas/autorizadas”. **Não são.** Os tickers `ZS=F`, `KC=F` e `BZ=F` vêm do Yahoo Finance, cujos termos não permitem redistribuir. CME, ICE e B3 exigem licença de market data para distribuição a terceiros. Em 03/12 o Bruno informou “uso próprio, não vai ser vendido”; a diretriz agora fala em “boletim externo” para tradings e transportadoras. **Decidir:** (a) o boletim é só do Bruno (cotações de bolsa OK como uso pessoal) ou (b) vai a terceiros (exige licença ou remover cotações de bolsa).
2. **2º contrato.** `ZS=F` é só o contrato contínuo (1º vencimento). O 2º contrato exige o código do vencimento (ex.: `ZSF27.CBT`) e regra de rolagem por calendário da bolsa. Proposta: tabela de vencimentos versionada em `config/` mais regra de rolagem testada.
3. **Prêmio de exportação Paranaguá.** Na diretriz, ele está no bloco CEPEA `uso_interno_ia`, ou seja, **não aparece no boletim**. Se o Bruno quiser o prêmio no boletim, é preciso outra fonte autorizada; não há fonte aberta oficial conhecida.
4. **IMEA.** Os termos de uso ainda não foram confirmados (como em #335). O preço físico, a paridade MT e a comercialização dependem disso para o boletim externo.
5. **ANA.** A diretriz cita `telemetriaws1.ana.gov.br`, o serviço legado. O código usa o **HidroWebService 2026** (manual de 20/02/2026, login SSO). A **cota de alerta/estiagem não vem da API**: precisa de uma tabela de referência por estação (ANA/SGB-CPRM, Sistema de Alerta), versionada e com fonte citada.
6. **Fretes.** Em 03/12 o Bruno disse “os fretes eu vou passar”; a diretriz cita IMEA/SIFRECA/ANTT/concessionárias. Proposta:
   - frete de mercado = entrada do Bruno (`INFORMADO`), com IMEA como complemento se os termos permitirem;
   - piso ANTT = **cálculo** a partir da tabela oficial vigente (Resolução ANTT) para o veículo padrão;
   - pedágio = tarifas publicadas pelas concessionárias/ANTT;
   - SIFRECA é pago (só com licença).
7. **Meta R$ 0.** É viável para Cloud Run Jobs, Cloud Scheduler (3 jobs grátis), BigQuery (10 GB de armazenamento e 1 TB/mês de consulta grátis) e Secret Manager (6 versões grátis). **Atenção:** o free tier de Cloud Storage vale só em `us-east1/us-west1/us-central1`. O bucket `nivon-data-raw-2026` em `southamerica-east1` gera custo de centavos por GB. Backfill de 10 anos de fontes volumosas (AIS/PortWatch) pode passar de 10 GB no BigQuery. Proposta: orçamento com alerta em R$ 1 e backfill limitado às séries usadas pelos 3 alvos da IA.
8. **Backfill de 5–10 anos.** Nem toda fonte tem histórico acessível:
   - line-up portuário e notícias **não têm** histórico público e acumulam a partir do início da coleta;
   - ANA, BCB, ANP, Comex, Conab, USDA, ANTT SIADE e CBOT têm histórico;
   - fretes de mercado dependem do que o Bruno tiver.

   Isso define o que cada alvo da IA consegue treinar (ver 6.4).
9. **Dois catálogos.** A `main` tem `config/boletim_catalogo.v1.json` (#347, itens do boletim). O rascunho #335 tem `config/fontes.yaml` (23 fontes, não integrado). A diretriz centraliza em `config/fontes.yaml`. Proposta: um único `config/fontes.yaml` com `fontes` e `boletim` (seção 4). O `boletim_catalogo.v1.json` vira gerado/removido, e o #335 é fechado e substituído.

---

## 3. Mapeamento do código: aproveitar, mover para `experimental/` ou remover

Base: `src/nivon` com 138 arquivos e cerca de 22 mil linhas; `scripts/` com 40 arquivos; 142 testes. A mudança de pastas será feita em etapas, com a suíte verde a cada PR e reexportações temporárias nos caminhos antigos.

| Destino | Módulos atuais aproveitados |
|---|---|
| `nucleo/` | `preflight_gcp_fontes`, `verificador_bytes_origem`, `transacoes_sqlite`, `registro_snapshots`, clientes BQ/GCS hoje embutidos nos coletores |
| `carga/` | `carga/coletor.py`, `carga/registro_fontes.py`, `carga/cadeia_observacoes.py`, `ingestao_fontes_reais`, `arquivo_raw_gcs`, `lote_cloud_recuperavel`, `carga_bigquery_fontes`, `verificacao_cloud_fontes`, `agro_bigquery_stage/loader/merge` |
| `fontes/bcb/` | `sgs11_gcp` (Selic 432/11), `scripts/ptax_bcb_bigquery_direto.py` |
| `fontes/ana/` | `ana_hidrowebservice`, `ana_gcp` |
| `fontes/anp/` | `agrobr_setoriais` (diesel), `anp_ppi` |
| `fontes/secex/` | `agrobr_mercados` (ComexStat) |
| `fontes/conab/` | `conab_incremental`, `conab_gcs_archive`, `conab_gcp_schema`, `conab_safras`, `conab_indice_progresso`, `progresso_conab_historico`, `conab_publicacoes`, `conab_resolver_anexo`, `captura_xlsx_conab` |
| `fontes/imea/` | `imea_publico`, `imea_lotes` (falta coletor; existe só validação) |
| `fontes/cepea/` | `cepea_web_primario` → `direito_uso="uso_interno_ia"` |
| `fontes/clima/` | `inmet_estacoes_publicas`, `inmet_historico`, `inmet_bdmep`, `cptec_previsao_brasilapi` |
| `fontes/antt/` | `antt_gcp_pipeline`, `coleta_antt`, `antt_gcs`, `antt_bigquery`, `antt_mdfe_volumes`, `antt_mdfe_catalogo`, `antt_rodovia_rgi_gcp`, `antt_anuario_rgi`, `antt_gcp_backfill_historico` (vira `--backfill`) |
| `fontes/portos/` | `lineup_portos`, `maritimo_*`, `maritime/` (fila e previsão de fila), mais **portar do AgroLogMT**: `official_lineup_html.py`, `official_lineup_pdf.py`, `lineup_normalizer.py` (Santos, Paranaguá, Vila do Conde/Barcarena, Santarém, Itaqui) |
| `fontes/usda/` | **portar do AgroLogMT**: `nass_quickstats*.py` (Crop Progress), `usda_wasde.py`, mais FAS Export Sales |
| `fontes/argentina/` | `argentina_magyp`, `coletor_granos_ar` (Bolsa de Cereales ainda sem código) |
| `analise/` | `motor_tendencias`, `dinamica_mercados_pit`, `dinamica_tendencias`, `inteligencia_corredores`, `conciliacao_corredores_ferrovia`, `maritime/maritime_queue_forecast` |
| `terminal/` | `terminal_web`, `terminal_snapshot_gcs`, `portal_interno`, `portal_gcs`, `painel_operacional` |
| `ops/` | `monitor_p0_workflows` (reescrever para ler `saude_fontes`), `auditoria_gcp_readonly`, `antt_vigia_revisoes`, `antaq_fonte_saude` |

**→ `experimental/`** (fora do modelo oficial):
- `integracoes_ia/`;
- `antaq_*`, exceto `antaq_fonte_saude`;
- `cemaden_ped`, `hidromet_publico_global`, `hidromet_pontual_cli`;
- `coletores_agro_ibge_wdi`, `piloto_gcp_wdi`, `coletor_bcra_v4`;
- `painel_trimodal_2025`, `corredores_multimodais_2025`, `painel_lancamento`;
- `diagnostico_*`, `catalogo_github`, `acessos_smoke_privado`, `consulta_analitica_bq`, `portwatch_fluxos`;
- `maritimo_portwatch_backfill` e a fonte Imbituba.

**→ remover após migração verificada:** tudo ligado ao **Neon**.
- workflows `cepea-neon-ingest`, `imea-neon-stage`, `conab-neon-ingest` e `ptax-neon-private-export`;
- `functions/` (3 arquivos);
- scripts de ponte Neon;
- `database/bigquery/nivon_neon_legado_schema.sql`.

São 20 arquivos que citam Neon. Pré-condição: CEPEA e IMEA rodando no coletor Cloud Run. Também saem os bootstraps de uso único (`bootstrap_tabelas_bq`, `bootstrap_tabelas_gcp`, `antt_gcp_piloto_2026`, `antt_gcp_preparar_piloto`, `antt_gcp_auditoria_historica`).

**Sem código em nenhum repositório (a construir):**
- CBOT/ICE (depende da decisão 2.1), etanol B3, DI futuro, Brent;
- notícias RSS (há `coleta_web`/`historico_noticias` em branches antigas, a avaliar);
- DNIT/PRF, piso ANTT/pedágio, fretes;
- line-up de Rio Grande, cota de alerta ANA;
- DERAL, Bolsa de Cereales PAS, USDA Export Sales.

---

## 4. Proposta enxuta de `config/fontes.yaml`

Arquivo único (JSON válido como YAML 1.2, sem PyYAML, como no #335), validado por teste. Ele substitui `boletim_catalogo.v1.json` e as 48 variáveis espalhadas.

```yaml
{
  "versao": 1,
  "fontes": {
    "ana": {
      "nome": "ANA HidroWebService",
      "modulo": "fontes.ana",
      "direito_uso": "aberto_oficial",        # aberto_oficial | uso_interno_ia | licenciado | informado_bruno
      "segredos": ["nivon-ana-identificador", "nivon-ana-senha"],
      "incremental": {"intervalo_h": 24, "ate_brt": "06:30"},
      "backfill": {"desde": "2015-01-01"},
      "series": {
        "cota_16030000": {"unidade": "cm", "estacao": "16030000", "nome": "Itacoatiara", "rio": "Amazonas"}
      },
      "situacao": "ativa"                      # ativa | em_construcao | bloqueada | experimental
    },
    "cepea": {"direito_uso": "uso_interno_ia", "exibir_no_boletim": false, "...": "..."}
  },
  "boletim": {
    "disparo_brt": "07:30",
    "contingencia": "ultimo_valido_com_etiqueta",
    "modulos": {
      "resumo_mercado": {"dias": "seg-sex", "itens": ["bcb.ptax", "bcb.selic", "..."]},
      "hidrologia":     {"dias": "seg-sex", "itens": ["ana.cota_16030000", "..."]},
      "portos":         {"dias": "ter", "itens": ["..."]},
      "especial_mensal": {"dia": 15, "regra": "ou_1o_dia_util_pos_conab"}
    }
  }
}
```

Regras verificadas por teste:
- toda fonte `exibir_no_boletim=true` tem `direito_uso` em `aberto_oficial`, `licenciado` ou `informado_bruno`;
- `uso_interno_ia` nunca aparece em `boletim.modulos`;
- todo `modulo` existe em `src/`;
- todo segredo listado é montado no deploy.

---

## 5. Os 6 workflows

A **coleta e o disparo do boletim saem do GitHub Actions**: rodam em Cloud Run Jobs agendados pelo Cloud Scheduler, que é confiável e cabe nos 3 jobs grátis. O Actions fica só com CI, deploy e auditoria.

| # | Workflow | Gatilho | Função |
|---|---|---|---|
| 1 | `ci.yml` | PR + push na main | testes, lint, validação de `fontes.yaml`, build da imagem sem push |
| 2 | `seguranca.yml` | PR + semanal | Gitleaks, Trivy (deps e imagem), SBOM Syft |
| 3 | `deploy-coletor.yml` | manual, só main, ambiente `producao` | Cloud Build + Cloud Run Job `nivon-coletor` + Scheduler (o #343, já pronto) |
| 4 | `deploy-boletim.yml` | manual, só main, ambiente `producao` | Job `nivon-boletim` (monta e entrega às 07h30) + terminal privado (IAP) |
| 5 | `saude-fontes.yml` | diário 10:45 UTC | lê `saude_fontes` + frescor no BigQuery (somente leitura); abre/atualiza issue se uma fonte do dia falhar |
| 6 | `backfill.yml` | manual, só main | executa `--backfill` de uma fonte e período no Cloud Run Job (sem cron) |

**Cloud Scheduler (3 grátis):**
- `nivon-coletor`: 06:15, 08:15, 09:15, 17:15 e 23:15 UTC;
- `nivon-boletim`: 10:30 UTC = 07h30 BRT;
- um job reservado para o treino semanal da IA.

**Variáveis (≤ 8):**
- GitHub `vars`: `NIVON_GCP_PROVIDER`, `NIVON_GCP_SERVICE_ACCOUNT`, `NIVON_GCP_PROJECT`, `NIVON_GCP_REGION`, `NIVON_GCS_BUCKET`;
- env do job: `NIVON_COLETOR_HABILITADO`, `NIVON_REVISAO`, `NIVON_BQ_DATASET`.

Segredos ficam no Secret Manager e não contam como variáveis.

---

## 6. Schema BigQuery proposto (para aprovação)

Datasets em `southamerica-east1`: `nivon_raw`, `nivon_silver`, `nivon_gold`, `nivon_ia` e `nivon_core` (operação). Todas as tabelas são particionadas, com `require_partition_filter`. **Ausência = NULL**: nenhuma coluna de valor é `NOT NULL` e nenhum `DEFAULT 0`.

### 6.1 RAW (GCS + manifesto)
Objetos em `gs://<bucket>/raw/<fonte>/<data_coleta>/<sha256>.<ext>`, imutáveis.

```sql
CREATE TABLE IF NOT EXISTS `nivon-data.nivon_raw.manifesto` (
  sha256 STRING NOT NULL, fonte STRING NOT NULL, url_origem STRING NOT NULL,
  gcs_uri STRING NOT NULL, content_type STRING, bytes INT64,
  data_coleta TIMESTAMP NOT NULL, data_publicacao TIMESTAMP,
  modo STRING NOT NULL,              -- incremental | backfill
  execucao_id STRING NOT NULL, direito_uso STRING NOT NULL
) PARTITION BY DATE(data_coleta) CLUSTER BY fonte
OPTIONS (require_partition_filter=TRUE);
```

### 6.2 Silver: observações canônicas (evolui a `nivon_observacoes` atual)

```sql
CREATE TABLE IF NOT EXISTS `nivon-data.nivon_silver.observacoes` (
  fonte STRING NOT NULL,             -- id em config/fontes.yaml
  serie STRING NOT NULL,             -- ex.: ana.cota_16030000, bcb.selic_meta
  entidade STRING,                   -- estação, porto, rota, UF, contrato
  data_referencia DATE NOT NULL,
  instante_referencia TIMESTAMP,     -- quando há hora (ANA, intradiário)
  data_publicacao TIMESTAMP,         -- NULL se a fonte não informa (nunca inventada)
  data_coleta TIMESTAMP NOT NULL,
  data_revisao TIMESTAMP,            -- preenchida quando a fonte revisa o valor
  valor NUMERIC,                     -- NULL = ausente (nunca 0)
  valor_texto STRING,                -- manchete/categoria quando não numérico
  unidade STRING,
  classe STRING NOT NULL,            -- OBSERVADO | INFORMADO | ESTIMADO | PROJETADO | INFERIDO
  situacao STRING NOT NULL,          -- VALIDO | QUARENTENA | REVISADO | SUPERADO
  direito_uso STRING NOT NULL,       -- aberto_oficial | uso_interno_ia | licenciado | informado_bruno
  qualidade STRING,                  -- QC da fonte (ex.: ANA APROVADO/SUSPEITO/RUIM)
  atributos JSON,
  sha256_raw STRING NOT NULL,
  fingerprint STRING NOT NULL        -- sha(fonte|serie|entidade|instante|valor|atributos)
) PARTITION BY DATE_TRUNC(data_referencia, MONTH) CLUSTER BY fonte, serie, entidade
OPTIONS (require_partition_filter=TRUE);
```

A chave do MERGE é `(fonte, serie, entidade, data_referencia, instante_referencia, fingerprint)`. Revisões entram como linha nova, e a anterior passa a `SUPERADO`.

### 6.3 Gold: boletim

```sql
-- Valor exibível por item e edição, já com contingência resolvida.
CREATE TABLE IF NOT EXISTS `nivon-data.nivon_gold.boletim_itens` (
  data_edicao DATE NOT NULL, modulo STRING NOT NULL, item STRING NOT NULL,
  entidade STRING, valor NUMERIC, unidade STRING,
  variacao_pct NUMERIC,              -- NULL se não há base comparável
  data_referencia DATE,              -- do dado exibido
  contingencia BOOL NOT NULL,        -- TRUE = último válido
  etiqueta STRING,                   -- "Atualizado em DD/MM" quando contingência
  fonte STRING NOT NULL, direito_uso STRING NOT NULL,
  serie_origem STRING NOT NULL, fingerprint_origem STRING
) PARTITION BY data_edicao CLUSTER BY modulo
OPTIONS (require_partition_filter=TRUE);

CREATE TABLE IF NOT EXISTS `nivon-data.nivon_gold.boletim_noticias` (
  data_edicao DATE NOT NULL, posicao INT64, titulo STRING NOT NULL, url STRING NOT NULL,
  veiculo STRING NOT NULL, publicado_em TIMESTAMP, coletado_em TIMESTAMP NOT NULL,
  pontuacao NUMERIC, sentimento INT64,  -- -1, 0, +1; NULL até classificar
  tags ARRAY<STRING>, hash_titulo STRING NOT NULL
) PARTITION BY data_edicao OPTIONS (require_partition_filter=TRUE);

CREATE TABLE IF NOT EXISTS `nivon-data.nivon_gold.boletim_edicoes` (
  data_edicao DATE NOT NULL, tipo STRING NOT NULL,   -- diario | especial_mensal
  gerado_em TIMESTAMP NOT NULL, entregue_em TIMESTAMP, canal STRING,
  itens_total INT64, itens_contingencia INT64, revisao_codigo STRING,
  gcs_uri_pdf STRING, sha256_pdf STRING
) PARTITION BY data_edicao OPTIONS (require_partition_filter=TRUE);
```

Regra proposta, a ser garantida por teste: o gerador do boletim recusa qualquer linha com `direito_uso='uso_interno_ia'`.

### 6.4 Feature Store e IA

```sql
CREATE TABLE IF NOT EXISTS `nivon-data.nivon_ia.features` (
  entidade STRING NOT NULL,          -- rota | porto | estação | praça
  data_base DATE NOT NULL,           -- data "as-of" do modelo
  feature STRING NOT NULL, valor NUMERIC,           -- NULL permitido
  disponivel_em TIMESTAMP NOT NULL,  -- point-in-time: só entra se publicado até data_base
  fonte STRING NOT NULL, direito_uso STRING NOT NULL, versao_feature STRING NOT NULL
) PARTITION BY data_base CLUSTER BY entidade, feature
OPTIONS (require_partition_filter=TRUE);

CREATE TABLE IF NOT EXISTS `nivon-data.nivon_ia.alvos` (
  alvo STRING NOT NULL,              -- target_frete_rotas | target_paridade_basis | target_risco_logistico
  entidade STRING NOT NULL, data_base DATE NOT NULL, horizonte_dias INT64 NOT NULL, -- 7 | 15 | 30
  valor_realizado NUMERIC, realizado_em DATE
) PARTITION BY data_base CLUSTER BY alvo, entidade
OPTIONS (require_partition_filter=TRUE);

CREATE TABLE IF NOT EXISTS `nivon-data.nivon_ia.previsoes` (
  alvo STRING NOT NULL, entidade STRING NOT NULL, data_base DATE NOT NULL,
  horizonte_dias INT64 NOT NULL, modelo STRING NOT NULL, versao_modelo STRING NOT NULL,
  previsto NUMERIC, p10 NUMERIC, p90 NUMERIC, classe_prevista STRING,
  explicacao JSON,                   -- top features (SHAP) + análogos históricos (RAG)
  gerado_em TIMESTAMP NOT NULL
) PARTITION BY data_base CLUSTER BY alvo, entidade
OPTIONS (require_partition_filter=TRUE);
```

**Viabilidade por alvo**, considerando o histórico disponível:
- `target_risco_logistico` (calado ANA): tem histórico longo e é o **primeiro** a treinar. A fila portuária só acumula a partir da coleta.
- `target_paridade_basis`: viável com CBOT, câmbio e IMEA, se os termos permitirem, mais CEPEA (`uso_interno_ia`).
- `target_frete_rotas`: depende do histórico de fretes que o Bruno tiver; sem ele, fica para depois de cerca de 1 ano de coleta.

Modelo inicial proposto: LightGBM em Cloud Run Job (CPU, cabe no free tier). O TFT fica para depois de haver volume que o justifique.

### 6.5 Operação

`nivon_core.saude_fontes` já existe e continua. Acrescenta-se a view `nivon_core.frescor_fontes`, com a última `data_referencia` válida por série e o atraso em dias.

---

## 7. Ordem proposta, depois da aprovação (um PR por etapa, suíte verde em cada)

1. `config/fontes.yaml` único + teste de regras de direito. Fecha #335 e remove `boletim_catalogo.v1.json`.
2. DDL das camadas (seção 6) no `preparar_coletor_gcp.sh`, com a Silver evoluindo a partir de `nivon_observacoes`.
3. Nova árvore `src/nivon/{nucleo,fontes,carga,analise,terminal,ops,experimental}`, com reexportações nos caminhos antigos.
4. Migrar CEPEA (`uso_interno_ia`) e IMEA para o coletor. Depois de 7 dias OK, desligar o Neon (workflows, `functions/`, pontes).
5. Workflows: chegar aos 6 e às ≤ 8 variáveis.
6. Fontes novas por módulo (diário → terça → quarta/sexta → mensal), com `--backfill` e `--incremental`.
7. `terminal/`: montador do boletim com contingência, e entrega pelo canal decidido pelo Bruno.
8. `analise/`: Feature Store → `target_risco_logistico` → os demais alvos.

## 8. PRs abertos que dependem desta decisão

- **#343** (deploy do coletor pelo Actions): conflito com a `main` resolvido na branch. Não foi integrado. **Pendência:**
  - o deploy pelo Actions não concede `run.invoker` ao Scheduler, e o #336 também não concede; um deploy novo feito só pelo Actions deixaria o Scheduler sem permissão;
  - o workflow ainda fixa a agenda antiga `15 11,17,23`.

  Ajustar os dois exige mudar um teste de política de IAM: **decisão do Bruno**.
- **#350**: o deploy nunca limpa segredos do job. CI verde, não integrado por causa desta diretriz.
- **#335**: substituído pela etapa 1.
- **#336, #324, #246**: rascunhos/abertos. Reavaliar na etapa 5.
