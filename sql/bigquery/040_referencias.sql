-- NIVON referências estáticas espelhadas de config/ (cotas ANA, rotas de frete).
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_silver.cotas_referencia_ana` (
  estacao STRING NOT NULL, tipo STRING NOT NULL,   -- atencao | estiagem | restricao_calado
  cota_cm NUMERIC,                                 -- NULL enquanto não houver fonte oficial
  fonte_oficial STRING, url STRING, data_documento DATE,
  versao_config STRING NOT NULL, carregado_em TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.nivon_silver.fretes_rotas` (
  rota_id STRING NOT NULL, origem STRING NOT NULL, destino STRING NOT NULL,
  distancia_km NUMERIC, veiculo_padrao STRING, eixos INT64, capacidade_t NUMERIC,
  versao_config STRING NOT NULL, carregado_em TIMESTAMP NOT NULL
);
