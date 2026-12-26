# Fuel Transmission — proposta NIVON
## Pergunta
Quanto e em que defasagem choques de Brent/câmbio e diesel se associam a mudanças no diesel MT e nos fretes das rotas?
## Variáveis
brent.brent_c1 e brent_eia.brent_spot (não misturar sem flag fallback), bcb.ptax_venda, anp.diesel_s10/s500 (revenda MT), src/nivon/anp_ppi.py (PPI estimado, fora do job), ficha homologada ANP distribuição (quando coletada), conab.frete_boletim, imea.frete_graos, fretes_informados.frete_historico. ANP produtores/importadores somente se a série já existente tiver contrato comprovado; PPI não é preço efetivo de produtor. Sem dados da frota/consumo, não atribuir margem.
## Fórmula
Brent_BRL/bbl = Brent_USD/bbl × FX; normalizar PPI/distribuição/revenda para R$/L e mesma especificação tributária/combustível; comparar elos somente se compatíveis. Diferencial R$/L entre elos não é margem líquida. Variação de diesel d_t = ln(D_t/D_t-1). Para frete rota r y_t=ln(F_rt/F_r,t-1), modelo distribuído de defasagens y_t = intercepto_r + soma(beta_k d_t-k) + efeitos sazonais + controles observados (safra/fluxos disponíveis). Elasticidade acumulada = soma beta_k, associativa, com erro robusto à autocorrelação; escolher k por validação temporal e parcimônia, não impor pesos. Alternativa engenheirada: Δcusto combustível R$/t = (km efetivo total / km_por_litro) × Δdiesel_R$/L / carga_t, com retorno, distância, consumo e carga observados/autorizados; caso contrário cenário explícito e sem valor preenchido. Custo marginal não prevê repasse comercial integral.
## Frequência
Diesel semanal e frete mensal na fase oficial; alinhar por semana ou agregar diesel em mês com datas disponíveis; sem interpolar. Brent/FX diário agregado com cutoff de publicação. Alterações de ICMS, mistura biodiesel e política de preços como quebras, não efeito automático.
## Validação
Baseline último frete/sazonal; comparar regressão com e sem diesel; MAE R$/t, MASE, cobertura, intervalos de coeficientes e estabilidade por regime; controles de oferta/demanda. Teste de eventos somente com dados point-in-time e contrafactual defensável.
## Incerteza
Intervalos por erro fora de amostra, bootstrap em blocos; sensibilidade a S10/S500, rota e defasagem. Separar preço observado, PPI estimado e frete inferido. Não garantir repasse/ROI.
## Referências
ANP https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/precos-de-paridade-de-importacao ; https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/composicao-e-estruturas-de-formacao-dos-precos ; https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/sintese-semanal-do-comportamento-dos-precos-dos-combustiveis . O PPI publicado é estimativa S&P, não venda; confirmar direitos.

## Governança comum
Proposta, não indicador implantado. Usar data de referência, publicação, coleta, vigência, vintage e evidência; somente informação conhecida na data de emissão. Sem dado válido: indisponível, jamais zero. Se defasado, informar data/idade. Direitos por fonte e modo interno/externo do config/fontes.yaml; não publicar séries restritas ou dados privados. Armazenar previsões antes da realização; avaliar por janela walk-forward, baseline sazonal e ingênuo; separar treino, validação e teste temporal. Relatar cobertura, erro, viés, intervalos, revisão e limites. Não calibrar no teste. Não afirmar causalidade por correlação. Pesos estimados apenas no treino, estabilidade e sensibilidade documentadas; sem base, publicar componentes, não escore composto.

## Homologação (Claude, 07/12/2026)

Metodologia aprovada para implementação; a fonte de diesel por UF (ANP vendas e preços) foi confirmada. **Não homologada** até a validação dos resultados.


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Proposta de validação — não executada.** Referência: ANP revenda semanal diesel S10/S500 MT separadamente e frete mensal Conab/autorizado por rota. Brent e PTAX regressoras; PPI estimado não é revenda. Walk-forward treino 2017–22, ajuste 2023, teste 2024–26, horizonte diesel 1 semana/frete 1 mês; choque 2026 no teste. Baselines persistência/sazonal e modelo sem diesel. MAE, MASE, direção, ganho incremental e estabilidade de coeficientes. Gate: MASE ≤0,90 frente melhor ingênuo, MAE frete ≥10% menor que modelo sem diesel, direção ≥55%, cobertura ≥80%, ≥24 previsões mensais por rota. Reprovar: manter séries, retirar alerta de repasse; associação não é causalidade.

Limiares propostos a homologar; somente dados publicados até a origem; sem vazamento temporal, sem ajuste no teste; registrar previsão e realizado. Série ou licença indisponível implica A VERIFICAR, não aprovação.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Critério aceito. ANP revenda semanal (`anp`), Brent, PTAX e frete Conab já são coletados. O teste incremental (MAE do frete ≥ 10% menor que o modelo sem diesel) é o critério certo para dizer que há repasse; associação não é causalidade. **Não homologado.**

## Homologação contra o BigQuery (Claude, 16/12/2026)

**VIÁVEL** como divergência descritiva. Diesel S10 MT semanal desde jan/2023; 42 pares mensais com o frete do Bruno. Correlação das variações mensais: entre −0,16 e +0,15 nas 4 rotas (sem defasagem e com 1 mês). A sazonalidade da safra domina, e não há associação mensal detectável. Não atribuir causa; regressão com sazonalidade só se superar a referência ingênua.

Detalhes e consultas: `docs/historico/HOMOLOGACAO_INTELIGENCIA_INTEGRADA_2026-12-16.md` (relatório de inteligência integrada, P0-02).
