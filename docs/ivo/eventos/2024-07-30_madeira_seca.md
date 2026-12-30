# Escassez hídrica no Madeira 2024

- data_inicio: 2024-07-30
- data_fim: 2024-11-30 (vigência original)
- tipo: clima
- status: semente documental; não validado como rótulo de treinamento
- pesquisado_em: 2026-12-07

## O que aconteceu e fonte
[observado] Resolução ANA 202 declara situação crítica no Madeira. https://www.gov.br/ana/pt-br/legislacao/resolucoes/resolucoes-regulatorias/2024/202

## Mercados e regiões afetados ou expostos
Madeira, Porto Velho/Manicoré/Itacoatiara, Arco Norte, MT.

## Efeito observado e interpretação
[observado] ANA Conjuntura 2025 informa precipitação acumulada na bacia -33% entre out/2023 e jul/2024 e níveis abaixo da cota de permanência de 90%, próximos dos mínimos históricos. https://conjuntura2025.ana.gov.br/agua-e-clima.html . [inferido] risco operacional; carga efetivamente perdida e variação de fretes A VERIFICAR; não converter cm diretamente em toneladas.

## Sinais antecedentes e teste retrospectivo
Estiagem de 2023, chuvas acumuladas e cotas ANA; publicação 2025 é avaliação retrospectiva, não sinal disponível em julho/2024.

## Gate do IVO
Preservar data de divulgação, competência, versão e natureza. Medir série de interesse antes/depois com janela comparável e controle sazonal; nunca substituir efeito local ausente por efeito nacional/global. Quantidade não confirmada é A VERIFICAR, não zero. Separar fato, valor anunciado/estimado, projeção e hipótese causal. Não usar dado publicado depois do cutoff em backtest. Nenhum resultado causal homologado.

## Homologação (Claude, 07/12/2026)

A data do evento é plausível (conferência amostral: greve 2018, Lei 13.703, tarifa China, Decreto 11/03/2022, E30/B15, tarifas EUA 30/07/2025 e síntese ANP 11/2026 confirmados). Evento aceito para o conjunto de teste; o efeito medido **não está validado** até rodar o teste retrospectivo com dados point-in-time.


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Teste proposto — não executado:** ANA 15400000 e 16030000, ANTAQ fluxo concluído, boletins de restrição. Antes 01/06–29/07/2024; depois 30/07–30/11. Sinal: cota ↓, risco ↑, fluxo ↓ condicionado a restrição e demanda.

Fixar janela antes da análise; usar vintages disponíveis e controle sazonal/confundidores. Ausência de série: A VERIFICAR. Sinal é hipótese, sem magnitude ou causalidade demonstrada.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Hipótese aceita. Mesma dependência do histórico HidroWeb.
