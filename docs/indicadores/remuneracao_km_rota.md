# Remuneração por km rodado após pedágio — proposta NIVON

Origem: P0-06 do relatório de inteligência integrada (ChatGPT, 15/12/2026), definição do Bruno. Homologação: `docs/historico/HOMOLOGACAO_INTELIGENCIA_INTEGRADA_2026-12-16.md`. **Status: metodologia aprovada; ranking BLOQUEADO; não implementado.**

## Pergunta
Entre as 9 rotas prioritárias, qual remunera melhor o transportador por km efetivamente rodado, descontado o pedágio que ele suporta? Não é margem, lucro, salário, frete mínimo nem calculadora de custo. Distinto do preço líquido agrícola (`basis_parity.md`).

## Fórmulas
- Receita = F (R$/t) × carga (t), ou o valor da viagem quando o contrato é por viagem.
- Receita após pedágio = receita + reembolso adicional comprovado − pedágio suportado pelo transportador.
- R$/km ida = receita após pedágio da ida ÷ km rodoviário da ida.
- R$/km ciclo = (receitas ida + retorno + reembolsos − pedágios suportados) ÷ (km ida + km retorno). Retorno vazio é simulação explicitamente identificada, nunca retorno real.
- Frete equivalente (R$/t) = (R$/km alvo × km + pedágio suportado − reembolso) ÷ carga. Não é preço mínimo.
- Pedágio incluso no frete: deduz uma vez. Pago direto pelo embarcador: despesa zero. Regra desconhecida: rota fica sem ranking.

## Insumos e estado (16/12/2026)
- Frete: `fretes_informados.frete_historico` (5 das 9 rotas) e `conab.frete` (inclui Sorriso→Paranaguá e Alto Araguaia).
- Distância: `config/fretes_rotas.yaml`, preenchida em 6 de 9 rotas. Faltam Dom Aquino, Itiquira e Alto Araguaia.
- Pedágio: praças de concessão por rota no mesmo arquivo. Rodovias estaduais sem cobertura em 8 rotas. Só tarifa vigente, sem histórico.
- Carga e veículo: coeficientes ANTT por eixos no arquivo; carga líquida usual, nunca o PBTC.
- Regra de pedágio no frete do PDF: **o frete informado já inclui o pedágio** (decisão do Bruno, 16/12/2026). O transportador suporta o pedágio: receita após pedágio = F × carga − pedágio da rota, deduzido uma única vez, sem reembolso adicional. Fretes CONAB e IMEA não herdam essa regra, que precisa ser confirmada por fonte.

## Aceite
Cálculo manual de uma rota conferido; testes de ausência, de reembolso e de pedágio incluso; divisão por zero impedida. Comparar só rotas com mesma origem, veículo, carga e período. Tarifa atual sobre frete passado só como cenário contrafactual, em separado. Rota com distância ou pedágio não verificados fica fora do ranking.

## Governança
Proposta, não indicador implantado. Uso interno. Sem API paga. Sem estimativa de distância em linha reta.
