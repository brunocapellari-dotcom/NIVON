-- NIVON IA: Feature Store point-in-time, alvos e previsões (Relatório de Alinhamento 6.4).
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_ia.features` (
  entidade STRING NOT NULL, data_base DATE NOT NULL,
  feature STRING NOT NULL, valor NUMERIC,
  disponivel_em TIMESTAMP NOT NULL,  -- só entra se publicado até data_base
  fonte STRING NOT NULL, direito_uso STRING NOT NULL, versao_feature STRING NOT NULL
)
PARTITION BY data_base CLUSTER BY entidade, feature
OPTIONS (require_partition_filter=TRUE);

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_ia.alvos` (
  alvo STRING NOT NULL,              -- target_frete_rotas | target_paridade_basis | target_risco_logistico
  entidade STRING NOT NULL, data_base DATE NOT NULL, horizonte_dias INT64 NOT NULL,
  valor_realizado NUMERIC, realizado_em DATE
)
PARTITION BY data_base CLUSTER BY alvo, entidade
OPTIONS (require_partition_filter=TRUE);

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_ia.previsoes` (
  alvo STRING NOT NULL, entidade STRING NOT NULL, data_base DATE NOT NULL,
  horizonte_dias INT64 NOT NULL, modelo STRING NOT NULL, versao_modelo STRING NOT NULL,
  previsto NUMERIC, p10 NUMERIC, p90 NUMERIC, classe_prevista STRING,
  explicacao JSON, gerado_em TIMESTAMP NOT NULL
)
PARTITION BY data_base CLUSTER BY alvo, entidade
OPTIONS (require_partition_filter=TRUE);
