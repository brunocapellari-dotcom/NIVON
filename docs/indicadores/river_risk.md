# River Risk — proposta NIVON
## Pergunta
Quais estações apresentam cota excepcionalmente baixa e qual risco probabilístico de restrição logística nos próximos dias, quando houver rótulo operacional?
## Variáveis
ana.cota_15400000 Porto Velho, 16030000 Itacoatiara, 17730000 Itaituba, 17900000 Santarém; ana.limite_* (Sala de Situação, em estiagem Cota 95%, INFORMADO); src/nivon/fontes/ana_telemetria.py. Chuva existente em clima_open_meteo.py (direitos internos conforme catálogo), previsão e histórico consistido ANA quando autorizado. Calado/trecho A VERIFICAR em comunicado oficial; não é a cota 95%. GloFAS somente após homologação do experimental, não variável obrigatória.
## Fórmula
Anomalia A_t = cota_cm − limite_cm (mesma estação e data); tendência = cota_t − cota_t-k em cm por k dias; percentil sazonal empírico F_estacao,mês(cota_t) calculado somente com anos anteriores, menor percentil = cota mais baixa. Se série insuficiente: mostrar cota e anomalia. Separar índice hidrológico de evento operacional R=1 se restrição comprovada em trecho e data; modelo logístico ou quantílico com cota, variação e chuva conhecida. Prob(R em h dias) calibrada no treino; pesos não definidos sem rótulos. Alternativa apenas previsão de cota com ETS/naive sazonal e probabilidade de cruzar limiar hidrológico, não probabilidade de fechamento.
## Frequência
Diária; última leitura do dia, timestamp e datum da régua; atualização de limites pelo boletim. Cuidado com horário, data de emissão do prognóstico e falhas.
## Validação
Cotas futuras consistidas versus previsão: MAE em cm, erro sazonal e cobertura do intervalo; para restrição, Brier, calibração, precisão/recall, lead time e falsos alarmes contra comunicados e operações registradas; avaliar separadamente Madeira e Tapajós. Se rótulo inexistente, declarar impossibilidade de validar probabilidade operacional.
## Incerteza
Intervalos empíricos por horizonte ou quantis; propagação de incerteza de chuva e mudanças de régua. Sem dado de batimetria, calado, tipo de embarcação, trecho, dragagem e restrição: não converter cota em toneladas ou navegabilidade.
## Referência
ANA https://www.gov.br/ana/pt-br/monitoramento ; src/nivon/fontes/ana_telemetria.py explica Cota 95% e reconciliação. Metodologia de risco proposta, não limiar de navegação ANA.

## Governança comum
Proposta, não indicador implantado. Usar data de referência, publicação, coleta, vigência, vintage e evidência; somente informação conhecida na data de emissão. Sem dado válido: indisponível, jamais zero. Se defasado, informar data/idade. Direitos por fonte e modo interno/externo do config/fontes.yaml; não publicar séries restritas ou dados privados. Armazenar previsões antes da realização; avaliar por janela walk-forward, baseline sazonal e ingênuo; separar treino, validação e teste temporal. Relatar cobertura, erro, viés, intervalos, revisão e limites. Não calibrar no teste. Não afirmar causalidade por correlação. Pesos estimados apenas no treino, estabilidade e sensibilidade documentadas; sem base, publicar componentes, não escore composto.

## Homologação (Claude, 07/12/2026)

Usa exatamente as 4 estações ANA aprovadas (16030000, 15400000, 17730000, 17900000), já presentes em `src/nivon/fontes/ana_telemetria.py` e `config/cotas_referencia_ana.yaml`. **Não homologado** até a validação dos resultados contra as secas de 2023 e 2024.


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Proposta de validação — não executada.** Referência: cotas diárias ANA consistidas nas quatro estações aprovadas 16030000 Itacoatiara, 15400000 Porto Velho, 17730000 Itaituba, 17900000 Santarém; boletins operacionais oficiais independentes e ANTAQ como complemento. Treino 2010–21 onde válido, ajuste 2022; congelar parâmetros e testar walk-forward 2023 e 2024 separadamente por estação, horizontes 7/14 dias. Avaliar julho–novembro ambos anos: Madeira 09/10–30/11/2023 e 30/07–30/11/2024; Tapajós 25/09–30/11/2024; Tapajós 2023 avaliar cota sem presumir restrição. Persistência/sazonal. MAE cm, MASE, cobertura intervalo 80%, recall, falso positivo e Brier skill. Gate por estação/ano/horizonte: MASE ≤0,90 frente melhor baseline, ≥85% dias válidos, cobertura intervalar 70–90%; alerta hidrológico recall ≥80%, falso positivo ≤20%; alerta operacional exige rótulos independentes, Brier skill ≥0,10 e ≥20 dias de cada classe. Cota95 não é calado. Reprovar: retirar previsão/alerta daquela estação, preservar cota observada; sem extrapolação.

Limiares propostos a homologar; somente dados publicados até a origem; sem vazamento temporal, sem ajuste no teste; registrar previsão e realizado. Série ou licença indisponível implica A VERIFICAR, não aprovação.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Critério aceito para as 4 estações aprovadas (16030000, 15400000, 17730000, 17900000), com as secas de 2023 e 2024 avaliadas separadamente. **Bloqueio de dado:** o treino 2010–21 precisa da série diária consistida do HidroWeb (`src/nivon/ana_hidrowebservice.py`); `ana_telemetria` só traz os últimos 10 dias. Antes do backtest, carregar o histórico das 4 estações. Alerta operacional só com rótulos independentes (boletins de restrição); cota não é calado. **Não homologado.**

## Homologação contra o BigQuery (Claude, 16/12/2026)

**VIÁVEL** (P1-01): cotas diárias das 4 estações desde 2010 e frete Sinop→Miritituba e Sapezal→Porto Velho mensal desde 2022. Cruzamento descritivo contemporâneo e defasado; limites oficiais só desde 30/11/2026. Cota não é calado.

Detalhes e consultas: `docs/historico/HOMOLOGACAO_INTELIGENCIA_INTEGRADA_2026-12-16.md` (relatório de inteligência integrada, P1-01).
