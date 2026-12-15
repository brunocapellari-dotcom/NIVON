# Greve nacional dos caminhoneiros

- data_inicio: 2018-05-21
- data_fim: 2018-05-31
- tipo: logística
- status: semente documental; não validado como rótulo de treinamento
- pesquisado_em: 2026-12-07

## O que aconteceu e fonte
[observado] MME registra paralisação de 21 a 31/05 e restrições no abastecimento. https://www.gov.br/mme/pt-br/assuntos/secretarias/petroleo-gas-natural-e-biocombustiveis/publicacoes-1/sistema-nacional-de-estoques-de-combustiveis-sinec/relatorio-final-gtp-sinec-2018.pdf#page=64

## Mercados e regiões afetados ou expostos
MT, BR-163/364/158/070, diesel, grãos, frigoríficos.

## Efeito observado e interpretação
[observado] IBGE: produção industrial nacional caiu 10,9% em maio frente a abril, dessazonalizada. https://agenciadenoticias.ibge.gov.br/agencia-sala-de-imprensa/2013-agencia-de-noticias/releases/21621-em-maio-producao-industrial-recua-10-9 . [observado] INDEA em 30/05 reportava um ponto de bloqueio em MT: https://www.indea.mt.gov.br/pt/-/9858025-mato-grosso-tem-apenas-um-ponto-de-bloqueio . [inferido] risco de interrupção e custo de transporte; efeito em R$/t por rota A VERIFICAR.

## Sinais antecedentes e teste retrospectivo
Convocação e trajetória diesel ANP antes de 21/05; verificar quando estavam públicas. Comparar frete/diesel e exportação em maio–junho com sazonalidade.

## Gate do IVO
Preservar data de divulgação, competência, versão e natureza. Medir série de interesse antes/depois com janela comparável e controle sazonal; nunca substituir efeito local ausente por efeito nacional/global. Quantidade não confirmada é A VERIFICAR, não zero. Separar fato, valor anunciado/estimado, projeção e hipótese causal. Não usar dado publicado depois do cutoff em backtest. Nenhum resultado causal homologado.

## Homologação (Claude, 07/12/2026)

A data do evento é plausível (conferência amostral: greve 2018, Lei 13.703, tarifa China, Decreto 11/03/2022, E30/B15, tarifas EUA 30/07/2025 e síntese ANP 11/2026 confirmados). Evento aceito para o conjunto de teste; o efeito medido **não está validado** até rodar o teste retrospectivo com dados point-in-time.


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Teste proposto — não executado:** ANP diesel semanal MT; Conab/fretes autorizados R$/t; Comex Stat exportação mensal em toneladas. Antes 01/04–20/05/2018 (semanal), abril (mensal); evento 21–31/05; depois junho. Sinal: pressão altista diesel/frete e redução temporária de fluxos; não inferir efeito semanal a partir de série mensal.

Fixar janela antes da análise; usar vintages disponíveis e controle sazonal/confundidores. Ausência de série: A VERIFICAR. Sinal é hipótese, sem magnitude ou causalidade demonstrada.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Hipótese aceita como direção a testar, não como efeito. As séries citadas já existem no NIVON ou estão homologadas; janela fixada antes da análise.
