# Freight Index — proposta NIVON
## Pergunta
O preço ofertado/praticado nas rotas de grãos de MT aumentou em relação ao próprio histórico, descontada mudança de composição?
## Variáveis autorizadas
config/fontes.yaml: conab.frete_boletim (src/nivon/fontes/conab_logistico.py; preço praticado mensal), conab.frete (conab_dados.py; separado), fretes_informados.frete_historico (histórico mensal privado), imea.frete_graos (interno; frequência conforme fonte), anp.diesel_s10 e s500, antt_mdfe.rota_t (volume declarado, cobertura parcial). config/fretes_rotas.yaml para identidade; não assumir distância/retorno sem cadastro.
## Fórmula
Para rota r, fonte s e produto p comparáveis, F(r,s,p,t) em R$/t. Índice por rota = 100 × F_t/F_base, base explícita, fixada antes do teste, sem preço faltante. Variação = F_t/F_(t-1) − 1; mensal vs mensal e semanal vs semanal, sem comparar publicação com competência. Cesta Laspeyres: 100 × soma(q_r0 F_rt)/soma(q_r0 F_r0), q_r0 toneladas verificadas em período-base prévio; MDF-e apenas cesta de cobertura declarada, não representativa do total. Na falta de tonelagem comparável, publicar índices por rota e mediana dos relativos com universo fixo explicitado (não índice de mercado ponderado). Alternativa encadeada: relativos pareados, divulgar rotas presentes, perda de cobertura e revisão. Não misturar oferta e contratado, fontes ou sentidos. Reais por t-km apenas quando distância rodoviária verificada.
## Frequência
Série oficial mensal, IMEA corrente conforme publicação; atualizar quando nova referência chega, não inventar série diária; manter relatório de latência e recorte.
## Validação
Conciliar tabelas Conab por edição e preço histórico informado; amostra de rotas com mesma condição; medir MAE R$/t, mediana erro %, direção, cobertura e diferença por fonte. Forecast de 1–4 semanas vs última observação e mesma época histórica; medir erro fora de amostra, não chamar frete ofertado de efetivo.
## Incerteza
Bootstrap em blocos por semana/mês e rota para cesta quando dados suficientes; fontes divergentes separadas. Sem dispersão de negócios, intervalo preditivo e não intervalo de amostragem do mercado. Limitações: carga, veículo, prazo, impostos, pedágio, retorno, sazonalidade e volume de oferta desconhecidos. Não extrapolar a disponibilidade de caminhões.
## Referências
Conab https://www.gov.br/conab/pt-br/atuacao/logistica/boletim-logistico ; metodologia de agregação Laspeyres IBGE https://www.ibge.gov.br/estatisticas/economicas/precos-e-custos/2077-np-sistema-nacional-de-indices-de-precos-ao-consumidor/9258-.html ; ANTT dados https://dados.antt.gov.br/ . Aplicação proposta, não índice oficial dessas entidades.

## Governança comum
Proposta, não indicador implantado. Usar data de referência, publicação, coleta, vigência, vintage e evidência; somente informação conhecida na data de emissão. Sem dado válido: indisponível, jamais zero. Se defasado, informar data/idade. Direitos por fonte e modo interno/externo do config/fontes.yaml; não publicar séries restritas ou dados privados. Armazenar previsões antes da realização; avaliar por janela walk-forward, baseline sazonal e ingênuo; separar treino, validação e teste temporal. Relatar cobertura, erro, viés, intervalos, revisão e limites. Não calibrar no teste. Não afirmar causalidade por correlação. Pesos estimados apenas no treino, estabilidade e sensibilidade documentadas; sem base, publicar componentes, não escore composto.

## Homologação (Claude, 07/12/2026)

Metodologia aprovada para implementação (sem pesos inventados; indisponível em vez de zero). **Não homologada** até a validação dos resultados.


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Proposta de validação — não executada.** Referência: frete contratado/informado autorizado R$/t por rota; Conab/IMEA como referências independentes quando não forem insumos. Fixar cesta, sentido, produto, pesos e cobertura; oferta ≠ realizado. Walk-forward mensal treino 2019–22, ajuste 2023, teste 2024–26, horizonte t+1. Persistência e sazonal anual. MAE, MASE, direção não nula e cobertura. Gate: MASE ≤0,90 frente melhor baseline, direção ≥55%, cobertura ≥80%, ≥24 meses por rota; cesta exige universo/pesos estáveis. Reprovar: divulgar apenas componentes e cobertura, sem índice representativo nem previsão.

Limiares propostos a homologar; somente dados publicados até a origem; sem vazamento temporal, sem ajuste no teste; registrar previsão e realizado. Série ou licença indisponível implica A VERIFICAR, não aprovação.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Critério aceito. A série de referência já é coletada (`conab.frete`, Frete.txt desde 2014, e `conab.frete_boletim`), então o backtest é viável sem fonte nova. Ajuste: no teste mensal 2024–26, mínimo de 24 meses por rota e cesta fixada em 2023, sem trocar rotas no teste. **Não homologado.**

## Homologação contra o BigQuery (Claude, 16/12/2026)

**VIÁVEL.** Histórico do Bruno completo (19 rotas × 55 meses, jan/2022–jul/2026); CONAB pesquisa mensal com Sorriso→Santos/Paranaguá/Rondonópolis/Alto Araguaia/Itaituba/Santarém desde out/2015; IMEA frete de grãos sem 2024–2025. Prova de conceito: desvio de jul/2026 contra a mediana de julho 2022–2025 (n=4): Sorriso→Rondonópolis −11,1%, Sorriso→Santos −6,1%, Sinop→Miritituba −3,5%, Sapezal→Porto Velho +17,6%. Com n pequeno, mostrar mediana e n, sem percentis. Pendência: PDF do Bruno com ago–dez/2026.

Detalhes e consultas: `docs/historico/HOMOLOGACAO_INTELIGENCIA_INTEGRADA_2026-12-16.md` (relatório de inteligência integrada, P0-01).
