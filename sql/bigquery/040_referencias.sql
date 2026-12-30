-- NIVON referências estáticas espelhadas de config/ (cotas ANA, rotas de frete).
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_silver.cotas_referencia_ana` (
  estacao STRING NOT NULL, tipo STRING NOT NULL,   -- atencao | estiagem | restricao_calado
  cota_cm NUMERIC,                                 -- NULL enquanto não houver fonte oficial
  fonte_oficial STRING, url STRING, data_documento DATE,
  versao_config STRING NOT NULL, carregado_em TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_silver.fretes_rotas` (
  rota_id STRING NOT NULL, origem STRING NOT NULL, destino STRING NOT NULL,
  distancia_km NUMERIC, pedagio_rs_eixo NUMERIC, fonte_pedagio STRING,
  versao_config STRING NOT NULL, carregado_em TIMESTAMP NOT NULL
);

-- Frete de mercado é R$/t (independe do veículo); piso ANTT e pedágio saem por veículo.
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_silver.fretes_veiculos_antt` (
  veiculo STRING NOT NULL,                         -- carreta_6_eixos | bitrem_7_eixos | rodotrem_9_eixos
  eixos INT64 NOT NULL, pbtc_t NUMERIC,
  capacidade_cacamba_t NUMERIC, capacidade_graneleiro_t NUMERIC,  -- carga líquida usual, não o PBTC
  fonte_capacidade STRING, data_capacidade DATE,
  ccd_rs_km NUMERIC, cc_rs NUMERIC,                -- NULL até a tabela oficial ANTT ser registrada
  resolucao STRING, url STRING, data_documento DATE,
  versao_config STRING NOT NULL, carregado_em TIMESTAMP NOT NULL
);

-- Cadastro agroindustrial de MT espelhado de config/cadastro_agroindustrial_mt.yaml: 1 linha por linha de dados do
-- CSV de pesquisa (evidência classificada ou LACUNA). Cada versão da config é ACRESCENTADA (nunca apaga a anterior);
-- a vigente é a de config_sha256 carregada por último (view abaixo). Valor ausente é NULL, nunca zero;
-- t/ano, t/safra e t/dia não são convertidos nem somados; "t" = a fonte não diz o período.
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_silver.cadastro_agroindustrial_evidencias` (
  evidencia_id STRING NOT NULL,
  arquivo_csv STRING NOT NULL, linha_csv INT64 NOT NULL,   -- índice da linha de dados, base 0, sem cabeçalho
  unidade_id STRING NOT NULL, unidade STRING NOT NULL, municipio STRING, tipo_planta STRING,
  cnpj_anp STRING,                                  -- titularidade pela capacidade autorizada ANP
  indicador STRING NOT NULL, valor NUMERIC, unidade_medida STRING, tipo_capacidade STRING,
  natureza STRING,                                  -- INFORMADO | PROJETADO
  data_referencia DATE, data_publicacao DATE,
  periodo STRING,                                   -- ano ou safra quando a fonte não imprime o dia
  fonte_nome STRING, fonte_nivel STRING, fonte_url STRING, trecho STRING,
  classificacao STRING NOT NULL,                    -- HOMOLOGADO_* | REALIZADO | PENDENTE | DIVERGENTE | QUARENTENA | ABAIXO_DO_CORTE | LACUNA
  motivo STRING, verificacao STRING, verificado_em DATE, verificacao_como STRING,
  correcoes STRING,                                 -- JSON [{campo, de, para, motivo}]: valor original preservado
  divergente_com STRING,
  versao_config STRING NOT NULL, config_sha256 STRING NOT NULL,
  carregado_em TIMESTAMP NOT NULL
);

CREATE OR REPLACE VIEW `${PROJECT_ID}.nivon_silver.cadastro_agroindustrial_vigente` AS
SELECT * FROM `${PROJECT_ID}.nivon_silver.cadastro_agroindustrial_evidencias`
WHERE (data_referencia IS NULL OR data_referencia >= DATE '2010-01-01')
AND config_sha256 = (
  SELECT config_sha256 FROM `${PROJECT_ID}.nivon_silver.cadastro_agroindustrial_evidencias`
  ORDER BY carregado_em DESC LIMIT 1);
