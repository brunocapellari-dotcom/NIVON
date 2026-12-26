# Pressão agrologística (chuva × colheita × comercialização × frete) — proposta NIVON

Origem: P0-03 (com P0-04 como insumo) do relatório de inteligência integrada (ChatGPT, 15/12/2026). Homologação: `docs/historico/HOMOLOGACAO_INTELIGENCIA_INTEGRADA_2026-12-16.md`. **Status: aprovado como metodologia; PARCIAL nos dados; não implementado.**

## Pergunta
Como a chuva está influenciando o ritmo da colheita e quais sinais de concentração da atividade agrícola coincidem com o frete acima ou abaixo do padrão histórico?

## Variáveis (BigQuery, 16/12/2026)
- Chuva observada: `clima.acum_7d`, `clima.acum_15d`, `clima.umidade_solo` (26 pontos, diário desde 2010). Referência histórica 2010–2024 (não é normal oficial).
- Chuva prevista: `clima.previsao_15d` (PROJETADO; arquivo só desde 10/12/2026, sem backtest possível ainda).
- Colheita: `conab.progresso_safra` MT (soja, milho 2ª, algodão; semanal desde abr/2022). `imea.colheita` parada em abr/2023 (não usar até o conserto).
- Comercialização: `imea.comercializacao` (cultura × safra; 23 meses esparsos; 2025–2026 quase vazio). Venda acumulada ≠ embarque.
- Frete: desvio sazonal da ficha `freight_index.md` (Bruno prioritário; CONAB e IMEA separados).

## Método
1. Chuva da janela antecedente por polo, com anomalia contra a referência histórica do próprio ponto. Observado e previsto sempre separados.
2. Avanço da colheita em pontos percentuais por semana, comparado com a mesma semana das safras anteriores. Volume recém-colhido = produção vintage × Δ% ÷ 100, rotulado como aproximação.
3. Avanço da comercialização em p.p. na frequência publicada, sem inventar frequência diária.
4. Desvio do frete na frequência comum (mensal), sem desagregar o mês em semanas.
5. Associação contemporânea e defasada, controlando safra e sazonalidade. Nunca usar dado revisado ou previsto depois do fato.
6. O sinal integrado só é emitido com os 4 componentes no mesmo recorte. Sem isso, sai "sinal parcial" com a lacuna nomeada. Alerta futuro baseado em previsão = hipótese até haver backtest com previsões arquivadas.

## Validação
Cadastro região → ponto de chuva → rota, versionado. Cobertura de cada componente por mês e safra. Períodos sem dado mostram "indisponível" e nunca geram falso alerta (testar com um mês vazio).

## Bloqueios
Coletor IMEA (comercialização e colheita) e os históricos IMEA de 2024–2025. Sem eles, a integração fica restrita a cerca de 20 meses.

## Governança
Proposta, não indicador implantado. Uso interno. Sem pesos subjetivos nem índice 0–100. Nada de "potencial aumento futuro" sem regra prognóstica validada.
