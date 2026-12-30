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
         JSON_VALUE(campos, '$.fonte') AS fonte,
         CAST(valor AS NUMERIC) AS valor_publicado,
         CASE WHEN origem = 'sinop' THEN -20 END AS spread, natureza AS natureza_original,
         ROW_NUMBER() OVER (
           PARTITION BY origem, destino, data_referencia, JSON_VALUE(campos, '$.fonte')
           ORDER BY data_coleta DESC, fingerprint DESC
         ) AS ordem
  FROM `${PROJECT_ID}.nivon_raw.nivon_observacoes`
  JOIN rotas ON JSON_VALUE(campos, '$.entidade') = CASE
    WHEN dataset_id = 'FRETES_INFORMADOS_SEMANAL_XLSX' THEN rotas.origem || '|' || rotas.destino
    -- Decisão de 28/12/2026: Sapezal usa a cotação publicada de Campo Novo do Parecis, sem spread.
    WHEN rotas.entidade = 'sapezal_porto_velho' THEN 'imea_campo_novo_do_parecis_porto_velho'
    ELSE rotas.entidade END
  WHERE data_referencia >= DATE '2010-01-01'
    AND ((dataset_id IN ('IMEA_INDICADORES_BOLETIM', 'IMEA_HISTORICO_INFORMADO_XLS')
          AND JSON_VALUE(campos, '$.fonte') = 'imea'
          AND JSON_VALUE(campos, '$.serie') = 'imea.frete_graos')
      OR (dataset_id = 'FRETES_INFORMADOS_SEMANAL_XLSX'
          AND JSON_VALUE(campos, '$.fonte') = 'fretes_informados'
          AND JSON_VALUE(campos, '$.serie') = 'fretes_informados.frete_semanal'
          AND JSON_VALUE(campos, '$.regra') = 'imea_frete_v1'))
    AND unidade = 'R$/t'
), escolha AS (
  -- Decisão de 29/12/2026: IMEA sem valor não é cotação; nesse caso vale o frete informado pelo Bruno.
  SELECT *, ROW_NUMBER() OVER (
           PARTITION BY origem, destino, data
           ORDER BY (valor_publicado IS NULL), (fonte = 'fretes_informados')
         ) AS prioridade
  FROM publicacoes WHERE ordem = 1
), vigente AS (
  -- No frete IMEA a referência é o dia publicado. O XLS histórico não informa o timestamp.
  SELECT entidade, origem, destino, data, data_publicacao, data_coleta, unidade, fonte, valor_publicado,
         CASE WHEN fonte = 'imea' THEN valor_publicado END AS valor_original,
         CASE WHEN fonte = 'fretes_informados' THEN valor_publicado - COALESCE(spread, 0)
              ELSE CEIL(valor_publicado / CAST(5 AS NUMERIC)) * 5 END AS valor_arredondado,
         spread,
         CASE WHEN origem = 'sinop' THEN 'sorriso'
              WHEN origem = 'sapezal' AND fonte = 'imea' THEN 'campo_novo_do_parecis' ELSE origem END AS origem_original,
         CASE WHEN origem = 'sinop' THEN 'calculado_spread'
              WHEN origem = 'sapezal' AND fonte = 'imea' THEN 'referencia_outra_origem' ELSE 'observado_arredondado' END AS tipo_registro,
         CASE WHEN origem = 'sinop' OR (origem = 'sapezal' AND fonte = 'imea') THEN 'ESTIMADO'
              WHEN fonte = 'fretes_informados' OR natureza_original = 'OBSERVADO' THEN 'INFORMADO' ELSE natureza_original END AS natureza
  FROM escolha WHERE prioridade = 1
)
SELECT entidade, origem, destino, data, data_publicacao, data_coleta, unidade, valor_original,
       valor_arredondado, spread, origem_original, tipo_registro, natureza,
       EXTRACT(ISOWEEK FROM data) AS semana_iso, EXTRACT(ISOYEAR FROM data) AS ano_iso,
       EXTRACT(MONTH FROM data) AS mes, EXTRACT(YEAR FROM data) AS ano,
       CASE WHEN fonte = 'fretes_informados' THEN valor_publicado
            ELSE valor_arredondado + COALESCE(spread, 0) END AS valor,
       fonte, 'Preço disponível do frete de grãos (IMEA)' AS indicador, 'imea_frete_v1' AS regra
FROM vigente;
