# Safra 2023/24 com redução de soja

- data_inicio: 2024-09-12 (12º levantamento; choque climático anterior)
- data_fim: 2024-09-12 (marco de divulgação)
- tipo: clima
- status: semente documental; não validado como rótulo de treinamento
- pesquisado_em: 2026-12-07

## O que aconteceu e fonte
[observado] Conab divulga balanço de safra com clima adverso. https://cast.conab.gov.br/post/2024-09-12_12_lev_graos/

## Mercados e regiões afetados ou expostos
Soja Brasil, especialmente Centro-Oeste; MT, esmagamento, exportação, frete.

## Efeito observado e interpretação
[observado: estimativa divulgada] Brasil 147,38 milhões t, redução de 7,23 milhões t vs safra anterior na edição. [inferido] possível alteração da oferta regional e demanda de frete; magnitude MT e impacto em preço A VERIFICAR por UF/município. Não atribuir redução nacional integralmente a MT.

## Sinais antecedentes e teste retrospectivo
Monitoramento chuva/temperatura e revisões de produtividade de cada levantamento Conab; identificar data real de publicação.

## Gate do IVO
Preservar data de divulgação, competência, versão e natureza. Medir série de interesse antes/depois com janela comparável e controle sazonal; nunca substituir efeito local ausente por efeito nacional/global. Quantidade não confirmada é A VERIFICAR, não zero. Separar fato, valor anunciado/estimado, projeção e hipótese causal. Não usar dado publicado depois do cutoff em backtest. Nenhum resultado causal homologado.

## Homologação (Claude, 07/12/2026)

A data do evento é plausível (conferência amostral: greve 2018, Lei 13.703, tarifa China, Decreto 11/03/2022, E30/B15, tarifas EUA 30/07/2025 e síntese ANP 11/2026 confirmados). Evento aceito para o conjunto de teste; o efeito medido **não está validado** até rodar o teste retrospectivo com dados point-in-time.
