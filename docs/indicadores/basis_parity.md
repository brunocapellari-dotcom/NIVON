# Basis & Parity — proposta NIVON
## Pergunta
Qual diferença entre a referência internacional, preço físico no porto e preço líquido estimado na praça MT, para mesma qualidade, entrega e data?
## Variáveis
cbot.soja_c1/c2 (contrato e vencimento, src/nivon/fontes/mercado_yahoo.py); bcb.ptax_venda (BRL/USD); dolar_fechamento quando autorizado; cepea.premio_paranagua (INFERIDO e interno; já deriva físico CEPEA menos CBOT), imea.soja_sorriso, imea.paridade_soja_mt, conab.frete_boletim/imea.frete_graos R$/t. Custos portuários, tributos, fobbing e qualidade se comprovados; não criar constantes.
## Fórmula
Para soja, bushel 60 lb = 27,2155422 kg. CBOT em US¢/bu, prêmio físico em US¢/bu: referência porto BRL/t = ((CBOT+prêmio)/100) × (1000/27,2155422) × FX. R$/sc60kg = R$/t × 0,06. Paridade praça = porto BRL/t − frete R$/t − demais custos comparáveis R$/t; se faltam custos, indicar paridade parcial, não líquida. Basis local = físico local em mesma moeda/unidade − futuro convertido, definir se inclui frete. Diferencial local vs paridade = físico − paridade. **Prêmio CEPEA existente é implícito, não cotação independente FOB**: usar como ponte algébrica ao preço físico porto; não contar prêmio duas vezes nem validar previsão com variável que contém o alvo. Alternativa: cotação futura + prêmio independente autorizado no mesmo vencimento; sem ela publicar diferença físico/CBOT. Não usar fator soja para milho; contrato de milho usa 56 lb/bu.
## Frequência
Diária dias úteis com corte de fechamento; alinhar timezone, mercado aberto e data; frete mensal/semana defasado etiquetado. Guardar rolagem, contrato e vencimento; evitar salto artificial de C1. PTAX não é câmbio efetivo do negócio.
## Validação
Comparar paridade calculada com IMEA em mesma praça/definição e físico, não forçar igualdade. MAE R$/sc, viés, variação, cobertura; decompose alteração em CBOT, prêmio, FX e custos mantendo interações explicitadas. Para previsão walk-forward, usar somente prêmio disponível na origem, sem vazamento.
## Incerteza
Cenários de frete, FX e custos com quantis históricos/intervalos; se custo essencial desconhecido, abstinência de líquido. Não prometer preço de venda nem confundir referência no porto com receita FOB real. Direitos CEPEA/IMEA/Yahoo limitam exportação.
## Referências
CME contrato soja https://www.cmegroup.com/markets/agriculture/oilseeds/soybean/specs ; USDA ERS conversão https://www.ers.usda.gov/data-products/oil-crops-yearbook/documentation ; fórmula vigente do prêmio no config/fontes.yaml.

## Governança comum
Proposta, não indicador implantado. Usar data de referência, publicação, coleta, vigência, vintage e evidência; somente informação conhecida na data de emissão. Sem dado válido: indisponível, jamais zero. Se defasado, informar data/idade. Direitos por fonte e modo interno/externo do config/fontes.yaml; não publicar séries restritas ou dados privados. Armazenar previsões antes da realização; avaliar por janela walk-forward, baseline sazonal e ingênuo; separar treino, validação e teste temporal. Relatar cobertura, erro, viés, intervalos, revisão e limites. Não calibrar no teste. Não afirmar causalidade por correlação. Pesos estimados apenas no treino, estabilidade e sensibilidade documentadas; sem base, publicar componentes, não escore composto.

## Homologação (Claude, 07/12/2026)

Metodologia aprovada para implementação: bushel = 27,2155422 kg; sc60 = R$/t × 0,06. **Não homologada** até a validação dos resultados contra séries observadas (backtest walk-forward).


## Pesquisa complementar (ChatGPT, 07/12/2026)

**Proposta de validação — não executada.** Referência independente: preço físico soja Sorriso/MT (IMEA, restrito) e Paranaguá (CEPEA, restrito); paridade IMEA somente se independente. Padronizar contrato CBOT, PTAX, R$/sc, qualidade e horário. Não validar contra prêmio implícito obtido do alvo. Walk-forward treino 2020–22, ajuste 2023, teste 2024–26, origem diária, horizonte 5 pregões; vintage real. Baselines persistência e sazonal. MAE R$/sc, MASE, direção não nula. Gate: MASE ≤0,90 frente melhor baseline, direção ≥55%, cobertura ≥80%, ≥100 previsões. Reprovar: manter componentes observados, retirar previsão. Testar identidade contábil separadamente.

Limiares propostos a homologar; somente dados publicados até a origem; sem vazamento temporal, sem ajuste no teste; registrar previsão e realizado. Série ou licença indisponível implica A VERIFICAR, não aprovação.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

Critério aceito com ajustes. (1) Com origem diária e horizonte de 5 pregões, os erros se sobrepõem: comparar com a baseline pelo teste de Diebold-Mariano com variância HAC, não só pela razão de MASE. (2) A referência IMEA/CEPEA é `uso_interno_ia`: serve para validação interna, não para publicar o erro. (3) Os limiares (MASE ≤ 0,90; direção ≥ 55%) ficam congelados antes de abrir o período de teste 2024–26. **Não homologado.**

## Homologação contra o BigQuery (Claude, 16/12/2026)

**PARCIAL.** CEPEA soja Paranaguá diário desde 2016 e frete Sorriso→Paranaguá CONAB mensal desde fev/2019. Preço de origem Sorriso insuficiente: IMEA sem 2024–2025; CONAB preço semanal só desde dez/2025. CBOT só desde nov/2026; usar o prêmio CEPEA. Não ranquear destinos sem par de preço comparável.

Detalhes e consultas: `docs/historico/HOMOLOGACAO_INTELIGENCIA_INTEGRADA_2026-12-16.md` (relatório de inteligência integrada, P0-05).
