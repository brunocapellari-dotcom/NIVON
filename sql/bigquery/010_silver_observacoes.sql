-- NIVON Silver: observações canônicas de todas as fontes (Relatório de Alinhamento 6.2).
-- Ausência = NULL (nenhuma coluna de valor NOT NULL, nenhum DEFAULT 0).
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_silver.observacoes` (
  fonte STRING NOT NULL,             -- id em config/fontes.yaml
  serie STRING NOT NULL,             -- ex.: ana.cota_16030000
  entidade STRING,                   -- estação, porto, rota, UF, contrato
  data_referencia DATE NOT NULL,
  instante_referencia TIMESTAMP,
  data_publicacao TIMESTAMP,         -- NULL quando a fonte não informa (nunca inventada)
  data_coleta TIMESTAMP NOT NULL,
  data_revisao TIMESTAMP,
  valor NUMERIC,
  valor_texto STRING,
  unidade STRING,
  classe STRING NOT NULL,            -- OBSERVADO | INFORMADO | ESTIMADO | PROJETADO | INFERIDO
  situacao STRING NOT NULL,          -- VALIDO | QUARENTENA | REVISADO | SUPERADO
  direito_uso STRING NOT NULL,       -- aberto_oficial | autorizado | uso_interno_ia | informado_bruno
  qualidade STRING,
  atributos JSON,
  sha256_raw STRING NOT NULL,
  fingerprint STRING NOT NULL
)
PARTITION BY DATE_TRUNC(data_referencia, MONTH)
CLUSTER BY fonte, serie, entidade
OPTIONS (require_partition_filter=TRUE,
  description='NIVON Silver: observações canônicas versionadas; revisões entram como linha nova');
