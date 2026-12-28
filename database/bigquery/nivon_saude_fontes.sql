-- Saúde por execução do Cloud Run Job nivon-coletor (uma linha por fonte).
-- Executar uma vez, pelo dono, antes do primeiro deploy do coletor.
CREATE TABLE IF NOT EXISTS `nivon-data.nivon_core.saude_fontes` (
  execucao_id STRING NOT NULL,   -- CLOUD_RUN_EXECUTION
  fonte STRING NOT NULL,         -- ptax | antt_ferrovia | conab | selic | ana | cepea | imea
  status STRING NOT NULL,        -- OK | FALHA | PARCIAL
  etapa_falha STRING,            -- coletor: "n:modulo" da 1ª etapa com erro; boletim: "edicao:<motivo>"
  codigo_saida INT64,
  inicio TIMESTAMP NOT NULL,
  fim TIMESTAMP,
  duracao_s FLOAT64,
  revisao STRING,                -- commit da imagem
  registrado_em TIMESTAMP,
  motivo STRING
)
PARTITION BY DATE(inicio)
CLUSTER BY fonte
OPTIONS (partition_expiration_days = 400,
         description = "Saúde das coletas do nivon-coletor; execução != frescor do dado");
