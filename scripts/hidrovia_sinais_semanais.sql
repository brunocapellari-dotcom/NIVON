-- Sinais diários já coletados pelo NIVON, agregados por semana (segunda a domingo) para a estimativa
-- semanal de barcaças (nivon.hidrovia.nowcast). Só leitura. Uma linha por (periodo, sinal):
--   periodo = segunda-feira da semana (sinal semanal) ou 1º dia do mês (sinal com sufixo ":mes").
-- Cada dia/mês entra pela coleta mais recente (revisões da fonte substituem as antigas).
-- Natureza de origem: PortWatch ESTIMADO (AIS), ANA OBSERVADO, ANTT MDF-e INFORMADO.
WITH ultimo AS (
  SELECT JSON_VALUE(campos, '$.serie') AS serie, JSON_VALUE(campos, '$.entidade') AS ent, data_referencia AS dia,
         SAFE_CAST(valor AS FLOAT64) AS v,
         ROW_NUMBER() OVER (PARTITION BY identidade ORDER BY data_coleta DESC) AS n
  FROM `__TABELA__`
  WHERE data_referencia >= '2010-01-01' AND valor IS NOT NULL
    AND ((dataset_id = 'IMF_PORTWATCH_PORTOS_DIARIO'
          AND JSON_VALUE(campos, '$.entidade') IN ('santarem', 'vila_do_conde_belem', 'itacoatiara'))
      OR (JSON_VALUE(campos, '$.serie') LIKE 'ana.cota_%'
          AND JSON_VALUE(campos, '$.entidade') IN ('17730000', '17900000', '15400000', '16030000'))
      OR (dataset_id = 'ANTT_PAINEL_MOVIMENTACAO_CARGAS' AND JSON_VALUE(campos, '$.serie') = 'antt_mdfe.chegada_t'
          AND JSON_VALUE(campos, '$.ncm4') IN ('1201', '1005')
          AND SPLIT(JSON_VALUE(campos, '$.entidade'), '|')[OFFSET(0)] IN ('itaituba', 'santarem', 'porto_velho', 'barcarena')))
),
d AS (SELECT * FROM ultimo WHERE n = 1 AND v IS NOT NULL)
SELECT CAST(DATE_TRUNC(dia, WEEK(MONDAY)) AS STRING) AS periodo,
       CONCAT(REPLACE(serie, 'portwatch.', 'pw_'), '|', ent) AS sinal,
       ROUND(SUM(v), 1) AS valor, COUNT(DISTINCT dia) AS dias
FROM d WHERE serie LIKE 'portwatch.%' GROUP BY 1, 2
UNION ALL
SELECT CAST(DATE_TRUNC(dia, WEEK(MONDAY)) AS STRING), CONCAT('ana_cota|', ent), ROUND(AVG(v), 1), COUNT(DISTINCT dia)
FROM d WHERE serie LIKE 'ana.cota_%' GROUP BY 1, 2
UNION ALL
SELECT CAST(DATE_TRUNC(dia, MONTH) AS STRING), CONCAT('mdfe_graos_t|', SPLIT(ent, '|')[OFFSET(0)], ':mes'),
       ROUND(SUM(v), 1), COUNT(*)
FROM d WHERE serie = 'antt_mdfe.chegada_t' GROUP BY 1, 2
ORDER BY 2, 1
