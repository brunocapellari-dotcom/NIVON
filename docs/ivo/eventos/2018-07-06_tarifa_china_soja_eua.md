# Tarifa chinesa sobre soja dos EUA

- data_inicio: 2018-07-06
- data_fim: A VERIFICAR por medida
- tipo: comércio
- status: semente documental; não validado como rótulo de treinamento
- pesquisado_em: 2026-12-07

## O que aconteceu e fonte
[observado] USDA/FAS reporta adicional de 25 pontos percentuais previsto para 06/07; USDA/ERS confirma implementação em julho. https://apps.fas.usda.gov/newgainapi/api/report/downloadreportbyfilename?filename=China+Announces+Tariff+Reductions+for+Asia-Pacific+Trade+Agreement+_Beijing_China+-+Peoples+Republic+of_6-28-2018.pdf#page=2 ; https://www.ers.usda.gov/data-products/charts-of-note/93371

## Mercados e regiões afetados ou expostos
Soja Brasil/EUA/China; MT, portos de exportação, prêmio e CBOT.

## Efeito observado e interpretação
[observado] USDA ERS (publicado 02/07/2019): China comprou quase 22 milhões t a menos dos EUA (-89%) entre out/2018 e mar/2019, vs igual janela anterior; Brasil +11,5 milhões t. [inferido] incentivo a desvio de origem; efeito em prêmio MT/frete A VERIFICAR. Não atribuir toda variação ao imposto.

## Sinais antecedentes e teste retrospectivo
Proposta tarifária em março e anúncio de junho (FAS); testar reação prévia e diferenciar anúncio/implementação.

## Gate do IVO
Preservar data de divulgação, competência, versão e natureza. Medir série de interesse antes/depois com janela comparável e controle sazonal; nunca substituir efeito local ausente por efeito nacional/global. Quantidade não confirmada é A VERIFICAR, não zero. Separar fato, valor anunciado/estimado, projeção e hipótese causal. Não usar dado publicado depois do cutoff em backtest. Nenhum resultado causal homologado.

## Homologação (Claude, 07/12/2026)

A data do evento é plausível (conferência amostral: greve 2018, Lei 13.703, tarifa China, Decreto 11/03/2022, E30/B15, tarifas EUA 30/07/2025 e síntese ANP 11/2026 confirmados). Evento aceito para o conjunto de teste; o efeito medido **não está validado** até rodar o teste retrospectivo com dados point-in-time.


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Teste proposto — não executado:** UN Comtrade importação chinesa HS1201 por origem (pendente), Comex Stat exportação brasileira à China, prêmio autorizado. Antes jan–jun/2018, depois jul–dez/2018 e outubro–março sazonal comparável. Sinal: participação EUA ↓, Brasil ↑; importação total indeterminada.

Fixar janela antes da análise; usar vintages disponíveis e controle sazonal/confundidores. Ausência de série: A VERIFICAR. Sinal é hipótese, sem magnitude ou causalidade demonstrada.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Hipótese aceita. O UN Comtrade da China tem dados mensais até 12/2024, o que cobre 2018 (ficha un_comtrade). `secex.exportacao_t` está disponível.
