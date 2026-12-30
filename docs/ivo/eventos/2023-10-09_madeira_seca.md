# Escassez hídrica no Madeira 2023

- data_inicio: 2023-10-09
- data_fim: 2023-11-30 (vigência original da declaração)
- tipo: clima
- status: semente documental; não validado como rótulo de treinamento
- pesquisado_em: 2026-12-07

## O que aconteceu e fonte
[observado] Resolução ANA 164 declara situação crítica; DOU 10/10. https://www.gov.br/ana/pt-br/legislacao/resolucoes/resolucoes-regulatorias/2023/164/

## Mercados e regiões afetados ou expostos
Madeira, Porto Velho–Itacoatiara, corredores de grãos MT/RO/AM.

## Efeito observado e interpretação
[observado] ANA reportou impacto em usos, inclusive navegação, e 6.538.079 t transportadas em 2022, referência pré-evento, não redução de 2023. https://www.gov.br/ana/pt-br/assuntos/noticias-e-eventos/noticias/ana-declara-situacao-critica-de-escassez-quantitativa-dos-recursos-hidricos-no-rio-madeira-ro-am/ . [inferido] risco de menor carregamento e desvio; Δcota, volume e frete durante evento A VERIFICAR por estação/trecho.

## Sinais antecedentes e teste retrospectivo
CMSE reconheceu crise em 04/10; séries ANA anteriores e El Niño, somente dados disponíveis na época.

## Gate do IVO
Preservar data de divulgação, competência, versão e natureza. Medir série de interesse antes/depois com janela comparável e controle sazonal; nunca substituir efeito local ausente por efeito nacional/global. Quantidade não confirmada é A VERIFICAR, não zero. Separar fato, valor anunciado/estimado, projeção e hipótese causal. Não usar dado publicado depois do cutoff em backtest. Nenhum resultado causal homologado.

## Homologação (Claude, 07/12/2026)

A data do evento é plausível (conferência amostral: greve 2018, Lei 13.703, tarifa China, Decreto 11/03/2022, E30/B15, tarifas EUA 30/07/2025 e síntese ANP 11/2026 confirmados). Evento aceito para o conjunto de teste; o efeito medido **não está validado** até rodar o teste retrospectivo com dados point-in-time.


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Teste proposto — não executado:** ANA 15400000 Porto Velho e 16030000 Itacoatiara; ANTAQ volume concluído Madeira. Antes 09/09–08/10/2023; depois 09/10–30/11. Sinal: cota ↓, risco hidrológico ↑, fluxo ↓ condicional a restrição e demanda. Exigir boletim operacional; cota não equivale a navegabilidade.

Fixar janela antes da análise; usar vintages disponíveis e controle sazonal/confundidores. Ausência de série: A VERIFICAR. Sinal é hipótese, sem magnitude ou causalidade demonstrada.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Hipótese aceita. Depende do histórico HidroWeb das 4 estações (ver river_risk) e de boletins de restrição como rótulo.
