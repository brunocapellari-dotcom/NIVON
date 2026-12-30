# Lei de pisos mínimos do transporte

- data_inicio: 2018-08-08
- data_fim: A VERIFICAR: regime com alterações
- tipo: política
- status: semente documental; não validado como rótulo de treinamento
- pesquisado_em: 2026-12-07

## O que aconteceu e fonte
[observado] Lei 13.703 de 08/08, publicada 09/08, institui política nacional de pisos mínimos. https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13703.htm

## Mercados e regiões afetados ou expostos
Rodoviário de cargas, grãos e fertilizantes, MT.

## Efeito observado e interpretação
[observado] mudança normativa, não mudança medida de preço. [inferido] pode alterar custo de contratação. Efeito observado em frete por rota A VERIFICAR; comparar tabelas ANTT vigentes na data e série Conab, sem usar redação consolidada de 2026 como vintage de 2018.

## Sinais antecedentes e teste retrospectivo
MP 832/2018 e greve; data de vigência e resolução específica devem ser preservadas.

## Gate do IVO
Preservar data de divulgação, competência, versão e natureza. Medir série de interesse antes/depois com janela comparável e controle sazonal; nunca substituir efeito local ausente por efeito nacional/global. Quantidade não confirmada é A VERIFICAR, não zero. Separar fato, valor anunciado/estimado, projeção e hipótese causal. Não usar dado publicado depois do cutoff em backtest. Nenhum resultado causal homologado.

## Homologação (Claude, 07/12/2026)

A data do evento é plausível (conferência amostral: greve 2018, Lei 13.703, tarifa China, Decreto 11/03/2022, E30/B15, tarifas EUA 30/07/2025 e síntese ANP 11/2026 confirmados). Evento aceito para o conjunto de teste; o efeito medido **não está validado** até rodar o teste retrospectivo com dados point-in-time.


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Teste proposto — não executado:** Conab/frete autorizado por rota e piso ANTT vigente. Antes mar–abr/2018; depois ago–out/2018, comparar rotas onde piso vinculante com demais. Maio–julho contém greve e medidas anteriores. Sinal: frete ↑ onde piso vinculante, não universal.

Fixar janela antes da análise; usar vintages disponíveis e controle sazonal/confundidores. Ausência de série: A VERIFICAR. Sinal é hipótese, sem magnitude ou causalidade demonstrada.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Hipótese aceita como direção a testar, não como efeito. As séries citadas já existem no NIVON ou estão homologadas; janela fixada antes da análise.
