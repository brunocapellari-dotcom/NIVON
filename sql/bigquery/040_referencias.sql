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
