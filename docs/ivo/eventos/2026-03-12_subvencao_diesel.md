# Choque de diesel e subvenção federal de março

- data_inicio: 2026-03-12
- data_fim: 2026-07-10 (perda de eficácia MP 1340; outros regimes distintos)
- tipo: energia
- status: semente documental; não validado como rótulo de treinamento
- pesquisado_em: 2026-12-07

## O que aconteceu e fonte
[observado] MP 1340 autorizou R$0,32/L de subvenção a produtores/importadores; https://legis.senado.gov.br/norma/42896455/publicacao/42897024 . ANP informa perda de eficácia em 10/07: https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/subvencao-2026

## Mercados e regiões afetados ou expostos
Diesel rodoviário, fretes MT, agricultura e transporte; choque internacional de oferta.

## Efeito observado e interpretação
[observado] ANP Síntese 11/2026, semana 08–14/03, preço médio de revenda diesel B S10 Brasil R$6,89/L, +12,03% semanal; https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/arq-sintese-semanal/2026/sintese-precos-11.pdf#page=1 . [inferido] pressão de custo sobre fretes; não atribuir alta à subvenção nem supor repasse 1:1. Efeito por rota MT A VERIFICAR.

## Sinais antecedentes e teste retrospectivo
Brent, câmbio, PPI e comunicados anteriores; comparar semanas ANP e preços de frete com datas de referência. Não misturar MP de maio/setembro com março.

## Gate do IVO
Preservar data de divulgação, competência, versão e natureza. Medir série de interesse antes/depois com janela comparável e controle sazonal; nunca substituir efeito local ausente por efeito nacional/global. Quantidade não confirmada é A VERIFICAR, não zero. Separar fato, valor anunciado/estimado, projeção e hipótese causal. Não usar dado publicado depois do cutoff em backtest. Nenhum resultado causal homologado.

## Homologação (Claude, 07/12/2026)

A data do evento é plausível (conferência amostral: greve 2018, Lei 13.703, tarifa China, Decreto 11/03/2022, E30/B15, tarifas EUA 30/07/2025 e síntese ANP 11/2026 confirmados). Evento aceito para o conjunto de teste; o efeito medido **não está validado** até rodar o teste retrospectivo com dados point-in-time.


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Teste proposto — não executado:** ANP diesel revenda MT semanal, Conab/frete autorizado mensal, Brent, PTAX, PPI estimado. Antes quatro semanas até 11/03/2026; depois quatro a oito semanas desde 12/03; fim vigência 10/07 separado. Sinal: choque externo pressiona diesel/frete ↑; subvenção pode moderar repasse frente baseline, não implica queda absoluta.

Fixar janela antes da análise; usar vintages disponíveis e controle sazonal/confundidores. Ausência de série: A VERIFICAR. Sinal é hipótese, sem magnitude ou causalidade demonstrada.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Hipótese aceita como direção a testar, não como efeito. As séries citadas já existem no NIVON ou estão homologadas; janela fixada antes da análise.
