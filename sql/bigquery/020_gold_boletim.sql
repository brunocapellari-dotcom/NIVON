-- NIVON Gold: boletim (Relatório de Alinhamento 6.3).
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_gold.boletim_itens` (
  data_edicao DATE NOT NULL, modulo STRING NOT NULL, item STRING NOT NULL,
  entidade STRING, valor NUMERIC, unidade STRING,
  variacao_pct NUMERIC,
  data_referencia DATE,
  contingencia BOOL NOT NULL,
  etiqueta STRING,
  fonte STRING NOT NULL, direito_uso STRING NOT NULL,
  modo_distribuicao STRING NOT NULL,
  serie_origem STRING NOT NULL, fingerprint_origem STRING
)
PARTITION BY data_edicao CLUSTER BY modulo
OPTIONS (require_partition_filter=TRUE);

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_gold.boletim_noticias` (
  data_edicao DATE NOT NULL, posicao INT64, titulo STRING NOT NULL, url STRING NOT NULL,
  veiculo STRING NOT NULL, publicado_em TIMESTAMP, coletado_em TIMESTAMP NOT NULL,
  pontuacao NUMERIC, sentimento INT64, tags ARRAY<STRING>, hash_titulo STRING NOT NULL
)
PARTITION BY data_edicao
OPTIONS (require_partition_filter=TRUE);

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_gold.boletim_edicoes` (
  data_edicao DATE NOT NULL, tipo STRING NOT NULL, modo_distribuicao STRING NOT NULL,
  gerado_em TIMESTAMP NOT NULL, entregue_em TIMESTAMP, canal STRING,
  itens_total INT64, itens_contingencia INT64, revisao_codigo STRING,
  gcs_uri STRING, sha256_conteudo STRING
)
PARTITION BY data_edicao
OPTIONS (require_partition_filter=TRUE);
