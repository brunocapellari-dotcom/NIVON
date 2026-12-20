# Port Pressure — proposta NIVON
## Pergunta
Quais portos apresentam fila, espera e carga programada excepcionalmente altas em relação à sua capacidade observada?
## Variáveis
portos.navios, portos.tonelagem, portos.espera_media (src/nivon/fontes/lineup_portos.py), portos_agencia.* separados, consulta_disponivel; porto_santos.movimento_mensal e porto_paranagua.movimento_mensal (autoridades), anec.embarque_semanal/mensal com flags de projeção, PortWatch (src/nivon/portwatch_fluxos.py fora do job; estimado; só após verificação). Cadastro porto|fluxo|produto. AIS em maritime/ não necessário para fase inicial.
## Fórmula
Para porto p/fluxo/produto, N escalas programadas distintas; W mediana/P90 de espera apenas com chegada observada e atracação ou censura; T toneladas programadas por janela explicitada, não total movimentado. P_T = T_janela / (tonelagem realizada histórica diária comparável × dias da janela) se houver denominador válido; é pressão relativa, não capacidade máxima. Normalizar cada componente pelo percentil histórico sazonal do mesmo porto/produto. Sem história ou denominador, publicar N/T/W e cobertura separadamente. Alternativa: calibrar pesos não negativos em modelo para espera futura/P90 ou atraso de embarque com walk-forward; sem rótulo não compor escore. Não somar linha oficial/agência; dedup por DUV/escala e não IMO único ao longo do tempo.
## Frequência
Snapshots diários, histórico por data de coleta; separar ETA/ETB e concluído, carga prevista e realizada. Mensário com defasagem mensal; usar último publicado à data. Janela 3/7/14 dias somente quando programação disponível.
## Validação
Reconciliar escalas por DUV e desatracação com autoridade portuária, volumes mensais e ANTAQ caso já homologada. Comparar previsão T de snapshot com volume concluído da janela, MAE t, cobertura, viés; espera com análise de sobrevivência/censura. PortWatch é estimado independente, não carga verdade. Registro de divergências CDP. Se consulta_disponivel=0, faltante, não fila zero.
## Incerteza
Intervalos por revisões históricas de programação e atrasos; sem histórico, não extrapolar. Sazonalidade, múltiplas cargas por escala, troca de berço, ausência de informação, capacidade distinta de produtividade. Sem inferir volume de trading, carga contratada ou disponibilidade de caminhão.
## Referências
PortWatch https://portwatch.imf.org/ ; IMF https://www.imf.org/en/publications/wp/issues/2026/05/19/nowcasting-country-level-trade-estimates-using-imf-portwatch-576176 ; fontes oficiais de line-up no módulo citado.

## Governança comum
Proposta, não indicador implantado. Usar data de referência, publicação, coleta, vigência, vintage e evidência; somente informação conhecida na data de emissão. Sem dado válido: indisponível, jamais zero. Se defasado, informar data/idade. Direitos por fonte e modo interno/externo do config/fontes.yaml; não publicar séries restritas ou dados privados. Armazenar previsões antes da realização; avaliar por janela walk-forward, baseline sazonal e ingênuo; separar treino, validação e teste temporal. Relatar cobertura, erro, viés, intervalos, revisão e limites. Não calibrar no teste. Não afirmar causalidade por correlação. Pesos estimados apenas no treino, estabilidade e sensibilidade documentadas; sem base, publicar componentes, não escore composto.

## Homologação (Claude, 07/12/2026)

Metodologia aprovada para implementação. **Não homologada** até a validação dos resultados.


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Proposta de validação — não executada.** Referência observada: escalas DUV/viagem, chegada/atracação/desatracação e tonelagem concluída reconciliadas com autoridades portuárias/ANTAQ; PortWatch estimado. Walk-forward treino 2021–23, ajuste 2024, teste 2025–26, horizontes 7/14 dias. Exigir snapshots reais; se ausentes, coleta prospectiva e adiar teste. Baselines persistência/sazonal por porto. MAE horas/toneladas, MASE, direção fila, reconciliação. Gate: correspondência ≥90% escalas, cobertura ≥80% dias, ≥100 origens por porto/horizonte, MASE ≤0,90 frente melhor baseline e direção ≥55%. Reprovar: publicar fatos/programação rotulada, sem escore preditivo.

Limiares propostos a homologar; somente dados publicados até a origem; sem vazamento temporal, sem ajuste no teste; registrar previsão e realizado. Série ou licença indisponível implica A VERIFICAR, não aprovação.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Critério aceito, com bloqueio real: o NIVON só tem line-ups desde o início da coleta, sem snapshots históricos. O teste é prospectivo e só começa a valer com 100 origens por porto e horizonte. Até lá o indicador publica só fatos rotulados, sem escore. **Não homologado.**

## Homologação contra o BigQuery (Claude, 16/12/2026)

**INVIÁVEL AGORA** (P1-05): snapshots de line-up só desde 04/12/2026. Reavaliar com 3 meses de histórico acumulado.

Detalhes e consultas: `docs/historico/HOMOLOGACAO_INTELIGENCIA_INTEGRADA_2026-12-16.md` (relatório de inteligência integrada, P1-05).
