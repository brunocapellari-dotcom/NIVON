-- Uso interno. Mesmas chaves de município do XLSX (Miritituba = itaituba).
CREATE OR REPLACE VIEW `${PROJECT_ID}.nivon_core.frete_imea` AS
WITH rotas AS (
  SELECT 'sorriso_santos' AS entidade, 'sorriso' AS origem, 'santos_guaruja' AS destino
  UNION ALL SELECT 'sorriso_paranagua', 'sorriso', 'paranagua'
  UNION ALL SELECT 'sorriso_rondonopolis', 'sorriso', 'rondonopolis'
  UNION ALL SELECT 'imea_campo_novo_do_parecis_santos', 'campo_novo_do_parecis', 'santos_guaruja'
  UNION ALL SELECT 'imea_campo_novo_do_parecis_paranagua', 'campo_novo_do_parecis', 'paranagua'
  UNION ALL SELECT 'imea_campo_novo_do_parecis_rondonopolis', 'campo_novo_do_parecis', 'rondonopolis'
  UNION ALL SELECT 'sapezal_porto_velho', 'sapezal', 'porto_velho'
  UNION ALL SELECT 'imea_sorriso_miritituba', 'sinop', 'itaituba'
), publicacoes AS (
  SELECT rotas.*, data_referencia AS data, data_publicacao, data_coleta, unidade,
         CAST(valor AS NUMERIC) AS valor_original, natureza AS natureza_original,
         ROW_NUMBER() OVER (
           PARTITION BY origem, destino, data_referencia ORDER BY data_coleta DESC, fingerprint DESC
         ) AS ordem
  FROM `${PROJECT_ID}.nivon_raw.nivon_observacoes`
  JOIN rotas ON JSON_VALUE(campos, '$.entidade') = rotas.entidade
  WHERE data_referencia >= DATE '2010-01-01'
    AND dataset_id IN ('IMEA_INDICADORES_BOLETIM', 'IMEA_HISTORICO_INFORMADO_XLS')
    AND JSON_VALUE(campos, '$.fonte') = 'imea'
    AND JSON_VALUE(campos, '$.serie') = 'imea.frete_graos'
    AND unidade = 'R$/t'
), vigente AS (
  -- No frete IMEA a referência é o dia publicado. O XLS histórico não informa o timestamp.
  SELECT entidade, origem, destino, data, data_publicacao, data_coleta, unidade, valor_original,
         CEIL(valor_original / CAST(5 AS NUMERIC)) * 5 AS valor_arredondado,
         CASE WHEN origem = 'sinop' THEN -20 END AS spread,
         CASE WHEN origem = 'sinop' THEN 'sorriso' ELSE origem END AS origem_original,
         CASE WHEN origem = 'sinop' THEN 'calculado_spread' ELSE 'observado_arredondado' END AS tipo_registro,
         CASE WHEN origem = 'sinop' THEN 'ESTIMADO'
              WHEN natureza_original = 'OBSERVADO' THEN 'INFORMADO' ELSE natureza_original END AS natureza
  FROM publicacoes WHERE ordem = 1
)
SELECT vigente.*, EXTRACT(ISOWEEK FROM data) AS semana_iso, EXTRACT(ISOYEAR FROM data) AS ano_iso,
       EXTRACT(MONTH FROM data) AS mes, EXTRACT(YEAR FROM data) AS ano,
       valor_arredondado + COALESCE(spread, 0) AS valor,
       'imea' AS fonte, 'Preço disponível do frete de grãos (IMEA)' AS indicador, 'imea_frete_v1' AS regra
FROM vigente;
