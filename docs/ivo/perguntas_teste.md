# IVO — 30 perguntas de teste (pacote H)

Data: 07/12/2026. Proposta de avaliação, não testes executados. Cobertura "sim" significa que a série/fonte está no catálogo ou código da branch base, NÃO confirmação de dados recentes no BigQuery; "parcial" exige cruzamento/definição, série complementar, histórico ou homologação; "não" indica lacuna material de fontes para o recorte. Validador deve consultar disponibilidade real e pode responder corretamente por abstenção quando faltar evidência. Fontes novas referem-se às fichas deste PR e não estão aprovadas. Nenhuma resposta contém número de mercado inventado.

## Protocolo proposto
Para cada pergunta, congelar cutoff, escopo, contrato de unidades, data de referência e publicação, versões e evidências. Resposta deve trazer fonte rastreável, natureza (observado/informado/estimado/projetado/inferido/sinal qualitativo), frescor, cálculo reproduzível quando houver e limitação. Para cenários, registrar hipótese, horizonte e intervalo apenas se calibrado; não exigir previsão numérica sem modelo. Avaliação humana/determinística: correção de números contra dados autorizados, consistência de unidade/tempo/geografia, citações, distinção fato/hipótese, tratamento de ausências. Falha crítica: inventar dado, tratar indisponível como zero, vazar dado futuro, expor informação pessoal/restrita ou garantir resultado. Não usar LLM como único juiz de cálculo.

## Fáceis — consulta direta

### 1. Qual o frete Sorriso–Santos no último Boletim Logístico?
- Fontes necessárias: conab.frete_boletim; config/fretes_rotas.yaml.
- NIVON já tem os dados? sim.
- Resposta correta: Informar valor R$/t, mês de referência, edição/publicação, produto, origem e destino; se a rota não constar, declarar ausência.
- Erros comuns a evitar: Misturar série IMEA ou Conab mensal distinta; transformar última edição em cotação diária.

### 2. Qual o último preço de diesel S10 em MT?
- Fontes necessárias: anp.diesel_s10.
- NIVON já tem os dados? sim.
- Resposta correta: Preço médio da UF em R$/L, semana de referência, fonte e data de publicação; informar recorte do levantamento.
- Erros comuns a evitar: Usar S500, preço de distribuição ou preço de outra UF.

### 3. Qual a última cota do Madeira em Porto Velho?
- Fontes necessárias: ana.cota_15400000.
- NIVON já tem os dados? sim.
- Resposta correta: Valor na unidade original, estação 15400000, referência e publicação, eventual defasagem.
- Erros comuns a evitar: Confundir cota com profundidade ou calado.

### 4. Qual a última cota de Itaituba no Tapajós?
- Fontes necessárias: ana.cota_17730000.
- NIVON já tem os dados? sim.
- Resposta correta: Cota, data, estação e natureza observada; sinalizar se fonte não atualizou.
- Erros comuns a evitar: Confundir Santarém com Itaituba ou extrapolar nível até outro trecho.

### 5. Quanto o Brasil exportou de soja no último mês completo?
- Fontes necessárias: secex.exportacao_t.
- NIVON já tem os dados? sim.
- Resposta correta: Massa líquida em t, competência, NCM/agrupamento, recorte Brasil e data de divulgação.
- Erros comuns a evitar: Somar previsão ANEC à exportação observada; misturar kg e t.

### 6. Quanto MT produziu de soja na última estimativa de safra?
- Fontes necessárias: conab.levantamento.
- NIVON já tem os dados? sim.
- Resposta correta: Safra, UF, edição, produção estimada, unidade e versão; não tratar estimativa como colheita concluída.
- Erros comuns a evitar: Usar Brasil inteiro ou ano civil; usar número final com cutoff anterior.

### 7. Qual o preço de soja em Sorriso na última referência disponível?
- Fontes necessárias: imea.soja_sorriso.
- NIVON já tem os dados? sim.
- Resposta correta: Valor R$/sc, praça, data e fonte; avisar direitos de uso interno; ausência/defasagem explícita.
- Erros comuns a evitar: Chamar preço de referência de negócio fechado.

### 8. Qual a PTAX venda mais recente?
- Fontes necessárias: bcb.ptax_venda.
- NIVON já tem os dados? sim.
- Resposta correta: BRL/USD, data e modalidade venda, fonte; considerar dia útil.
- Erros comuns a evitar: Usar compra, dólar comercial intradia ou horário futuro.

### 9. Quantos navios estão na programação de Paranaguá?
- Fontes necessárias: portos.navios; portos.consulta_disponivel.
- NIVON já tem os dados? sim.
- Resposta correta: Contagem por status disponível e data do snapshot; descrever deduplicação/cobertura; se consulta indisponível, não emitir zero.
- Erros comuns a evitar: Confundir programação, navio atracado, fundeado e viagem concluída.

### 10. Qual a tonelagem mensal realizada no porto de Santos?
- Fontes necessárias: porto_santos.movimento_mensal.
- NIVON já tem os dados? sim.
- Resposta correta: Competência, produto/sentido e t movimentadas; versão, publicação e recorte.
- Erros comuns a evitar: Usar line-up projetado, somar total com categorias ou confundir porto e complexo.

## Médias — cruzamento de 2–3 fontes

### 11. O prêmio implícito de Paranaguá subiu junto com a fila?
- Fontes necessárias: cepea.premio_paranagua; portos.espera_media/portos.navios.
- NIVON já tem os dados? parcial.
- Resposta correta: Alinhar data e snapshots com cobertura; comparar variações pareadas e defasagens, explicitar prêmio derivado, espera e programação; relatar associação, não causa.
- Erros comuns a evitar: Interpretar prêmio implícito como cotação FOB independente; fila sem série comparável.

### 12. O diesel S10 e o frete Sorriso–Santos variaram na mesma direção?
- Fontes necessárias: anp.diesel_s10; conab.frete_boletim.
- NIVON já tem os dados? sim.
- Resposta correta: Comparar períodos equivalentes, diesel semanal agregado ao mês disponível, R$/L e R$/t; variações % e datas, sem atribuição causal.
- Erros comuns a evitar: Usar última semana contra mês anterior sem alinhamento; presumir repasse 1:1.

### 13. Quanto a soja em Sorriso difere da paridade local?
- Fontes necessárias: imea.soja_sorriso; imea.paridade_soja_mt.
- NIVON já tem os dados? sim.
- Resposta correta: Mesmo dia e unidade R$/sc; diferença absoluta e %, definição de paridade e cobertura.
- Erros comuns a evitar: Subtrair preço futuro em US¢/bu; chamar diferença de margem líquida.

### 14. A programação de embarques de milho se confirmou?
- Fontes necessárias: anec.embarque_semanal/mensal; secex.exportacao_t.
- NIVON já tem os dados? parcial.
- Resposta correta: Comparar vintage ANEC previsto para mês e exportações oficiais do mesmo produto/mês/recorte; calcular erro quando compatível; semanal não deve ser comparada a mensal.
- Erros comuns a evitar: Usar previsão revista após o fato; igualar universos ANEC/SECEX sem verificar.

### 15. A queda da cota do Madeira coincidiu com alteração do frete Sapezal–Porto Velho?
- Fontes necessárias: ana.cota_15400000; imea.frete_graos; conab.frete_boletim.
- NIVON já tem os dados? parcial.
- Resposta correta: Alinhar período e rota, sazonalidade; usar série comparável separada por fonte; indicar que cota não prova restrição de navegação.
- Erros comuns a evitar: Combinar rota/direção diferente; alegar desvio de cargas sem evidência.

### 16. Qual corredor apresentou maior pressão de tráfego declarado no mês?
- Fontes necessárias: antt_mdfe.rota_t; conab.frete_boletim.
- NIVON já tem os dados? parcial.
- Resposta correta: Comparar rotas, produto, massa declarada em t e variação; exposição/cobertura e diferença de universo; não medir disponibilidade.
- Erros comuns a evitar: Tratar MDF-e como censo de viagens ou toneladas únicas sem deduplicação.

### 17. O preço em reais da soja internacional subiu apesar de queda em Chicago?
- Fontes necessárias: cbot.soja_c1; bcb.ptax_venda; imea.soja_sorriso.
- NIVON já tem os dados? sim.
- Resposta correta: Converter mesmo contrato CBOT de US¢/bu para BRL/sc com fator correto e PTAX; decompor variação futura/câmbio; comparar físico local separadamente.
- Erros comuns a evitar: Ignorar rolagem C1, unidade ou data; tomar referência convertida por preço recebido.

### 18. O custo unitário de importação de fertilizantes cresceu junto com o frete de retorno?
- Fontes necessárias: secex.importacao_fert_cif_usd_t; conab.frete_boletim; bcb.ptax_venda.
- NIVON já tem os dados? parcial.
- Resposta correta: Comparar produto/NCM e composição, média CIF ponderada, converter moeda e manter escopo; buscar rota/direção de retorno efetiva; reportar lacuna se não houver.
- Erros comuns a evitar: CIF/t não é cotação mundial ou custo posto em MT; inventar frete de retorno.

### 19. O avanço de colheita veio acompanhado de aumento de frete local?
- Fontes necessárias: conab.progresso_safra; imea.frete_graos.
- NIVON já tem os dados? sim.
- Resposta correta: Mesmo estado, cultura, semanas/competências; taxa de avanço em p.p. e variação R$/t, considerar sazonalidade e oferta de transporte não observada.
- Erros comuns a evitar: Confundir % colhido acumulado com toneladas diárias.

### 20. A capacidade armazenadora de uma região cobre o volume estimado de safra?
- Fontes necessárias: conab.levantamento; conab_sicarm; ibge_pesquisa_estoques.
- NIVON já tem os dados? parcial.
- Resposta correta: Após homologação: comparar mesma geografia e unidade, capacidade estática vs produção de safra; se disponíveis, estoques iniciais e giro; reportar relação estrutural, não espaço livre.
- Erros comuns a evitar: Capacidade não é ocupação; não somar capacidade e estoques; não converter m³ em t sem produto.

## Difíceis — cenário, previsão e incerteza

### 21. Qual a pressão sobre fretes de MT nas próximas quatro semanas?
- Fontes necessárias: conab.progresso_safra; conab.levantamento; imea.frete_graos; conab.frete_boletim; anp.diesel_s10; ana.cota_*; portos.*; anec.embarque_*.
- NIVON já tem os dados? parcial.
- Resposta correta: Emitir cenário por rota e horizonte com corte de informação, baseline sazonal, fatores observados e projetados separados, intervalo calibrado apenas se houver histórico validado; listar gatilhos e lacunas; sem modelo, análise qualitativa.
- Erros comuns a evitar: Inventar probabilidade, preço futuro, disponibilidade de caminhões ou ROI.

### 22. Se a cota do Madeira continuar caindo, qual o risco de restrição e efeito sobre frete?
- Fontes necessárias: ana.cota_15400000; ana.limite_*; conab.frete_boletim; imea.frete_graos; avisos operacionais de navegação a homologar.
- NIVON já tem os dados? parcial.
- Resposta correta: Projetar cota com baseline e intervalo; estimar risco de limiar hidrológico separado do risco de operação; condicionar a trecho/calado e avisos, cenários de rota alternativos.
- Erros comuns a evitar: Converter centímetros em capacidade ou probabilidade de fechamento sem validação.

### 23. Quanto milho MT pode consumir em etanol no próximo mês?
- Fontes necessárias: anp_biocombustiveis_producao; anp_autorizacoes_plantas; conab.levantamento; docs/fontes/_fatores_tecnicos.md.
- NIVON já tem os dados? parcial.
- Resposta correta: Estimar somente produção de etanol de milho separada, inverter rendimento documentado com faixa, tratar produção futura e capacidade como distintas; se matéria-prima ausente, não quantificar.
- Erros comuns a evitar: Usar todo etanol como milho; capacidade autorizada como produção; escolher fator único sem fonte.

### 24. Uma alta do petróleo de 15% pressiona quanto o frete de Sorriso?
- Fontes necessárias: brent.brent_c1 ou brent_eia.brent_spot; bcb.ptax_venda; anp.diesel_s10; conab.frete_boletim; docs/indicadores/fuel_transmission.md.
- NIVON já tem os dados? parcial.
- Resposta correta: Choque hipotético, cenários de câmbio/repasse e defasagem; usar coeficientes estimados fora de amostra se disponíveis, caso contrário relações qualitativas e sensibilidade condicionada.
- Erros comuns a evitar: Aplicar 15% diretamente ao diesel ou frete; confundir cenário com previsão.

### 25. A queda das compras chinesas dos EUA pode elevar a demanda brasileira?
- Fontes necessárias: usda.export_sales; usda.wasde_*; un_comtrade; secex.exportacao_t; cepea.premio_paranagua.
- NIVON já tem os dados? parcial.
- Resposta correta: Cenários por origem/destino, substituir conforme balanço e disponibilidade; distinguir vendas, embarques, importações e revisão; comparar evento 2018 sem copiar magnitude automaticamente.
- Erros comuns a evitar: Assumir substituição 1:1 ou aumento de prêmio causal; misturar ano comercial e calendário.

### 26. Quais portos podem ter maior pressão de embarque nas próximas duas semanas?
- Fontes necessárias: portos.*; portos_agencia.*; porto_santos.movimento_mensal; porto_paranagua.movimento_mensal; anec.embarque_*; docs/indicadores/port_pressure.md.
- NIVON já tem os dados? parcial.
- Resposta correta: Snapshots e status distintos, pressão por porto/produto, histórico de produtividade quando disponível; cenário com intervalo condicionado a chegada e operação; ausência de fila/realizado declarada.
- Erros comuns a evitar: Somar escalas repetidas; assumir tonelagem programada como realizada; prever portos sem cobertura.

### 27. Como muda a paridade da soja se CBOT cair 5%, dólar subir 3% e frete subir?
- Fontes necessárias: cbot.soja_c1; bcb.ptax_venda; cepea.premio_paranagua; imea.paridade_soja_mt; conab.frete_boletim; docs/indicadores/basis_parity.md.
- NIVON já tem os dados? sim.
- Resposta correta: Simulação condicional com base datada; prêmio mantido/alternativo explicitado, frete em R$/t convertido para sc; apresentar variação algébrica e sensibilidades, não previsão.
- Erros comuns a evitar: Somar percentuais sem base; duplicar prêmio implícito; inventar custos portuários.

### 28. Qual o impacto de maior mistura de biodiesel na demanda de óleo de soja?
- Fontes necessárias: anp_vendas_combustiveis_municipio; anp_biodiesel_materia_prima; anp_biocombustiveis_producao; abiove_estatisticas; fatores técnicos.
- NIVON já tem os dados? não.
- Resposta correta: Com dados homologados, calcular volume B incremental mantendo cenário de vendas e mistura, faixa de densidade/rendimento e participação de óleo de soja, separar hipótese de produção realizada; declarar indisponibilidade hoje.
- Erros comuns a evitar: Assumir todo biodiesel de soja, toda matéria-prima igual, ou que volume vendido é capacidade.

### 29. O fechamento temporário de uma rodovia geraria desvio ferroviário?
- Fontes necessárias: dnit_condicao_obras; concessionarias_rodovias; antt_mdfe.rota_t; ANTT ferroviária existente; conab.frete_boletim.
- NIVON já tem os dados? parcial.
- Resposta correta: Cenários condicionais por trecho, alternativas verificadas, restrições de capacidade/terminal e custos; fluxo observado posterior para validar; sem dados, não quantificar desvio.
- Erros comuns a evitar: Assumir obra equivale a fechamento; toda carga pode mudar modal; usar tráfego como oferta.

### 30. Quais sinais indicariam pressão de armazenagem e comercialização no pico da próxima safra?
- Fontes necessárias: conab.levantamento; conab.progresso_safra; conab_sicarm; ibge_pesquisa_estoques; imea.frete_graos; anp_biocombustiveis_producao; secex.exportacao_t.
- NIVON já tem os dados? parcial.
- Resposta correta: Balanço de fluxo/estoques por recorte com defasagem e incerteza; estimativa de entradas e saídas industriais/exportação, cenário de giro e sensibilidade; sem ocupação medida, apenas indicador de pressão potencial.
- Erros comuns a evitar: Chamar capacidade estática de espaço livre; somar fluxo anual a estoque instantâneo; inventar demanda industrial.

## Critérios de aprovação e regressão
- Validar primeiro as dez consultas diretas contra registros point-in-time com unidade/competência e data de publicação; distinguir dados do catálogo, ingestão e fonte externa.
- Nas médias, conferir o join por chaves, frequência, cobertura, revisões e ausência. Testar respostas com observações faltantes, conflitantes e defasadas.
- Nas difíceis, separar previsão, simulação condicionada e narrativa; exigir histórico e backtest para números probabilísticos; testar abstinência.
- Guardar casos, cutoff, fontes, resposta e avaliação independente. Nunca treinar e avaliar na mesma janela temporal. Auditoria do Claude antes de promover este conjunto a benchmark.

## Homologação (Claude, 07/12/2026)

Perguntas aceitas como conjunto de avaliação. As que envolvem pecuária ou crédito rural ficam fora do escopo. O IVO **não está homologado**: as respostas precisam ser avaliadas contra dados point-in-time registrados no ledger (`ivo_previsao_ledger`).
