# Safra 2020/21: quebra do milho

- data_inicio: 2021-09 (dia 01 no nome é chave de mês, NÃO data do choque)
- data_fim: 2021-09 (12º levantamento)
- tipo: clima
- status: semente documental; não validado como rótulo de treinamento
- pesquisado_em: 2026-12-07

## O que aconteceu e fonte
[observado] 12º levantamento Conab publicado em setembro aponta perdas relacionadas ao clima. https://www.gov.br/agricultura/pt-br/assuntos/noticias/2022/producao-de-graos-na-safra-2020-21-tem-volume-estimado-em-252-3-milhoes-de-toneladas

## Mercados e regiões afetados ou expostos
Milho segunda safra, Brasil/MT; ração, etanol, exportação.

## Efeito observado e interpretação
[observado: publicação de estimativa] Brasil 85,75 milhões t de milho vs 102,5 milhões t safra anterior (-16,4% informado). Previsão de exportação de 22 milhões t e queda de 37% era projetada, não embarque realizado. [inferido] menor oferta pode alterar basis e competição interna; efeito específico MT a confirmar nos levantamentos UF e frete.

## Sinais antecedentes e teste retrospectivo
Chuva insuficiente, geada em regiões afetadas, atraso da soja e revisão mensal Conab; reconstruir vintages, não usar relatório final em previsão anterior.

## Gate do IVO
Preservar data de divulgação, competência, versão e natureza. Medir série de interesse antes/depois com janela comparável e controle sazonal; nunca substituir efeito local ausente por efeito nacional/global. Quantidade não confirmada é A VERIFICAR, não zero. Separar fato, valor anunciado/estimado, projeção e hipótese causal. Não usar dado publicado depois do cutoff em backtest. Nenhum resultado causal homologado.

## Homologação (Claude, 07/12/2026)

A data do evento é plausível (conferência amostral: greve 2018, Lei 13.703, tarifa China, Decreto 11/03/2022, E30/B15, tarifas EUA 30/07/2025 e síntese ANP 11/2026 confirmados). Evento aceito para o conjunto de teste; o efeito medido **não está validado** até rodar o teste retrospectivo com dados point-in-time.


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Teste proposto — não executado:** Vintages Conab milho MT, Comex Stat exportação e IMEA preço restrito. Antes divulgações jun–ago/2021, depois setembro e exportações out–dez. Sinal: revisão produção ↓ se quebra estadual confirmada; pressão preço ↑ e exportação ↓ condicionais. Data do relatório não é início do choque.

Fixar janela antes da análise; usar vintages disponíveis e controle sazonal/confundidores. Ausência de série: A VERIFICAR. Sinal é hipótese, sem magnitude ou causalidade demonstrada.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Hipótese aceita. **Risco de vazamento:** o arquivo da Conab não traz a data de cada levantamento, então é preciso o calendário oficial de divulgação antes do teste. Séries disponíveis: `conab.levantamento_uf`, `secex.exportacao_t`, `ibge.lspa` (vintage mensal, sem vazamento).
