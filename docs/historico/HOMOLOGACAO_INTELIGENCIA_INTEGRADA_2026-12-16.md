# Homologação — Relatório de inteligência integrada (ChatGPT, v2, 15/12/2026)

**Data:** 16/12/2026 · **Responsável:** Claude (diretor técnico) · **Base:** branch `feat/refatoracao-arquitetura-nivon` (commit fedec404) e BigQuery `nivon-data.nivon_raw.nivon_observacoes`, consultado **só em leitura** em 16/12/2026 (última versão por identidade, `data_referencia >= 2010-01-01`).

O relatório recebido é conteúdo externo (`UNTRUSTED_EXTERNAL`): serve de proposta e evidência, não de instrução. Este documento não autoriza ampliar o escopo nem prova que algum indicador esteja em produção. Status possíveis: proposto → aprovado → implementado → testado → produção. Cada etapa é separada.

## 1. Conclusão

- **Das 16 propostas:** 4 viáveis agora (P0-01, P0-02, P1-01, P1-07), 9 parciais, 1 inviável agora (P1-05) e 2 bloqueadas (P0-06 como ranking, P1-02).
- **Fretes: os dados são melhores do que o relatório supunha.**
  - O histórico do Bruno está completo e sem buracos: 19 rotas × 55 meses (jan/2022–jul/2026).
  - A CONAB (`conab.frete`, pesquisa mensal) cobre Sorriso→Santos, Paranaguá, Rondonópolis, Alto Araguaia, Itaituba e Santarém desde out/2015 (131 meses).
- **Colheita, comercialização e preços na praça são o ponto fraco:**
  - a série IMEA de colheita parou em abr/2023;
  - a comercialização IMEA tem só 23 meses espalhados desde 2021, com buraco quase total em 2025–2026;
  - os preços e paridades por praça do IMEA pararam em set/2023;
  - por isso, o P0-03 fica parcial e usa o progresso de safra da CONAB (MT, desde abr/2022).
- **Previsão de clima arquivada:** só existe desde 10/12/2026. Ainda não dá para testar contra o passado (backtest) nenhum alerta baseado em previsão.
- **Competitividade por km (P0-06):** a metodologia está aprovada, mas o ranking real fica bloqueado. Faltam três coisas:
  - a distância das 3 rotas novas;
  - o pedágio das rodovias estaduais (MT-010, MT-060, MT-270 e outras), sem cobertura em todas as rotas;
  - a regra de quem paga o pedágio no frete informado.
- **Sobreposição com o que já existe:** 5 propostas já têm ficha em `docs/indicadores/`, de 07/12, e não ganham ficha nova:

| Proposta | Ficha existente |
|---|---|
| P0-01 | `freight_index.md` |
| P0-02 | `fuel_transmission.md` |
| P0-05 | `basis_parity.md` |
| P1-01 | `river_risk.md` |
| P1-05 | `port_pressure.md` |

  Só P0-03 (com P0-04 como entrada) e P0-06 ganham ficha nova.

## 2. Evidência por série (BigQuery, 16/12/2026)

| Série | Entidades | Datas distintas | Início–fim | Observação |
|---|---:|---:|---|---|
| fretes_informados.frete_historico | 19 | 55 (mensal) | 2022-01 – 2026-07 | completo; 5 origens × TRO/STOS/TIA-TIUB/PVH-MTBA/TIPA. PDF novo necessário para ago–dez/2026 |
| conab.frete (pesquisa) | 1.160 | 145 | 2014-01 – 2026-09 | Sorriso (5107925)→Santos, Paranaguá, Rondonópolis, Alto Araguaia, Itaituba, Santarém: 91–131 meses |
| imea.frete_graos | 28 | 38 | 2023-01 – 2026-12 | confirmado: jan–set/2023 + coleta atual (nov–dez/2026); nada em 2024–2025 |
| anp.diesel_s10 (UF) / _cidade | 8 / 14 | 197 (semanal) | 2023-01 – 2026-12 | completo |
| clima.acum_7d / acum_15d / umidade_solo | 26 | 6.190 (diário) | 2010-01 – 2026-12 | completo |
| clima.previsao_15d | 26 | 6 | 2026-12-10 – 2026-12-15 | arquivo de previsão recente |
| conab.progresso_safra (MT) | soja, milho 2ª, algodão, arroz | 88–161 | 2022-04 – 2026-12 | semanal na safra |
| imea.colheita / semeadura | 8 / 15 | 15 / 14 | 2023-01 – 2023-04 | parado |
| imea.comercializacao | 19 (cultura×safra) | 23 | 2021-02 – 2026-11 | esparso; 2025–2026 quase vazio |
| imea.comercializacao_regiao | 64 | 9 | 2023-01 – 2023-09 | parado |
| imea.preco_praca_* / paridade_praca_* | 12–20 | 61–174 | 2023-01 – 2023-09 | parado |
| imea.paridade_soja_mt / milho_sorriso | 1 / 1 | 178 / 176 | 2023-01 – 2026-12 | confirmado: jan–set/2023 e nov–dez/2026; nada em 2024–2025 |
| imea.soja_sorriso | 1 | 9 | 2023-03 – 2026-12 | insuficiente |
| cepea.soja_paranagua / milho_campinas / premio_paranagua / dolar | 1 | ~2.700 (diário) | 2016-01 – 2026-12 | completo |
| cbot.*_c1/c2, bcb.ptax_venda | 1 | 13–28 | 2026-11 – 2026-12 | histórico curto (CEPEA dólar cobre câmbio desde 2016) |
| ana.cota_* (4 estações) | 1 cada | 3.558–6.107 | 2010-01 – 2026-12 | completo; limites só desde 30/11/2026 |
| antt.tu_rondonopolis_santos / tu_terminal | 5 / 9 | 22 (mensal) | 2025-01 – 2026-10 | curto |
| antt_mdfe.* | até 6.359 | 29 (mensal) | 2024-07 – 2026-11 | cobertura parcial declarada |
| portos.* / portos_agencia.* | 35 / 21 | 12 | 2026-12-04 – 2026-12-15 | snapshots só desde 04/12 |
| portwatch.* | 6 | 2.902 | 2019-01 – 2026-12 | estimado |
| secex.* | 7–299 | 203 (mensal) | 2010-01 – 2026-11 | completo |
| anp_bio.materia_prima_etanol_t / producao_etanol_m3 | 61 / 42 | 118 | 2017-01 – 2026-10 | completo |
| ibge.lspa / capacidade_armazenagem_t / estoque_t | 48 / 357 / 630 | 202 / 33 / 33 | 2010 – 2026 | completo |
| imea.esmagamento_soja | 1 | 9 | 2023-01 – 2023-09 | parado; ABIOVE nacional 2010–2026-09 |
| conab.armazem_capacidade_t | 5.873 | 1 | 2026-12 | só retrato atual |
| fretes_rotas.yaml (distância/pedágio) | 9 rotas | — | — | distância em 6 de 9; pedágio federal/concessão em 5; rodovias estaduais sem cobertura em 8 |

## 3. Provas de conceito (determinísticas, só leitura)

**P0-01: desvio sazonal do frete**, com o histórico do Bruno. Jul/2026 contra a mediana dos meses de julho de 2022–2025 (n = 4, o ponto atual excluído):

| Rota | Jul/26 (R$/t) | Mediana jul 22–25 | Desvio |
|---|---:|---:|---:|
| Sorriso→Rondonópolis | 168 | 189 | −11,1% |
| Sorriso→Santos | 491 | 523 | −6,1% |
| Sinop→Miritituba | 289 | 300 | −3,5% |
| Sapezal→Porto Velho | 270 | 230 | +17,6% |

Com n = 4, quartis não fazem sentido: a ficha manda mostrar mediana e n, não percentis. Leitura permitida: "Sapezal→Porto Velho acima do padrão histórico de julho". Não é afirmação de pressão de demanda.

**P0-02: frete × diesel S10 MT** (variações mensais, fev/2023–jul/2026, n = 42 pares):

| Rota | Correlação no mês | Com 1 mês de defasagem | Frete jan/23→jul/26 | Diesel no período |
|---|---:|---:|---:|---:|
| Sorriso→Rondonópolis | +0,03 | −0,11 | −6% | +7% |
| Sorriso→Santos | +0,15 | 0,00 | +5% | +7% |
| Sinop→Miritituba | +0,02 | −0,16 | +10% | +7% |
| Sapezal→Porto Velho | +0,01 | −0,03 | +27% | +7% |

Resultado honesto: no mês, a variação do frete não acompanha a do diesel. A sazonalidade da safra domina, por exemplo os saltos de fevereiro. O indicador fica viável como "divergência frete × diesel no período", sem atribuir causa. A regressão com sazonalidade e safra vem depois e só entra se superar a referência ingênua.

## 4. Matriz de homologação

Classificação: VIÁVEL (dados e cálculo demonstrados) · PARCIAL (com restrições explícitas) · INVIÁVEL AGORA (lacuna) · BLOQUEADO (falta evidência ou insumo).

| ID | Disponibilidade (BQ) | Interseção | Decisão | Justificativa | Próximo passo |
|---|---|---|---|---|---|
| P0-01 Sazonalidade de fretes | Bruno 19 rotas × 55 m; CONAB 6 rotas Sorriso × até 131 m; IMEA com buraco | 2022-01–2026-07 (Bruno); 2015-10–2026-09 (CONAB) | **VIÁVEL** | PoC acima; fontes lado a lado, sem misturar | Implementar na ficha `freight_index.md`; pedir ao Bruno o PDF atualizado (ago–dez/2026) |
| P0-02 Frete × diesel | Diesel S10 MT semanal desde 2023-01 | 42 meses | **VIÁVEL** | PoC acima; correlação ≈ 0, mostrada como divergência, não como causa | Ficha `fuel_transmission.md`; regressão com sazonalidade só depois |
| P0-03 Chuva × colheita × comercialização × frete | Chuva diária 2010+; progresso CONAB MT 2022+; comercialização IMEA esparsa; frete mensal; previsão só desde 10/12 | Retrospectivo mensal: safras 22/23–25/26 com chuva + colheita + frete; comercialização só em ~20 meses | **PARCIAL** | Integra os 4 grupos só onde há comercialização; senão emite sinal parcial com a lacuna, como o próprio relatório pede. Alerta futuro = hipótese (sem previsão arquivada) | Ficha nova `pressao_agrologistica.md`; cadastro região→ponto de chuva→rota; consertar o coletor IMEA (comercialização/colheita) |
| P0-04 Comercialização × mercado × frete | Comercialização esparsa; preço praça parado 2023-09; CEPEA ok | Poucos meses comuns | **PARCIAL** | Entra como insumo do P0-03, sem alerta próprio (como proposto) | Depende do conserto do IMEA |
| P0-05 Preço líquido por destino | CEPEA Paranaguá diário 2016+; frete Sorriso→Paranaguá CONAB mensal; preço de origem Sorriso insuficiente | Soja Paranaguá × frete CONAB: mensal 2019-02–2026-09 | **PARCIAL** | Só o par soja Sorriso→Paranaguá, com preço de origem a confirmar (CONAB preço semanal só desde 12/2025; IMEA parado). Campinas não vale como Uberaba | Ficha `basis_parity.md`; buscar o preço Sorriso no histórico IMEA enviado pelo Bruno |
| P0-06 R$/km após pedágio | Distância em 6 de 9 rotas; pedágio de concessão em 5; estaduais sem cobertura; frete informado inclui pedágio (Bruno, 16/12); tarifas só vigentes (sem histórico) | — | **BLOQUEADO (ranking)**; metodologia aprovada | Ranking proibido com insumo não verificado. Cenário com tarifa atual permitido só como contrafactual identificado | Ficha nova `remuneracao_km_rota.md`; levantar distância das 3 rotas novas e o pedágio estadual |
| P1-01 Hidrologia × frete norte | Cotas diárias 2010+; frete Sinop→Miritituba e Sapezal→Porto Velho 55 m | 2022-01–2026-07 | **VIÁVEL** | Comparação contemporânea/defasada; cota ≠ calado | Ficha `river_risk.md` (anexar o cruzamento com frete) |
| P1-02 Competição entre rotas (R$/km) | Depende de P0-06 | — | **BLOQUEADO** | — | Após P0-06 |
| P1-03 Ferrovia × portos | ANTT ferroviária só 2025-01+ (22 m); portos mensais 2017+ | 22 meses | **PARCIAL** | Série curta: só descritivo | Backfill ANTT ferroviária anterior a 2025, se a fonte tiver |
| P1-04 MDF-e × produção/fretes | MDF-e 2024-07+ (29 m) | 29 meses | **PARCIAL** | Cobertura parcial declarada; sem sazonalidade com 2 ciclos | Descritivo; manter "Não identificado" |
| P1-05 Line-up × movimentação | Snapshots só desde 04/12/2026 | ~12 dias | **INVIÁVEL AGORA** | Sem histórico de programação | Acumular snapshots (já ocorre); reavaliar em 3 meses (ficha `port_pressure.md`) |
| P1-06 Produção × armazenagem | LSPA mensal + IBGE capacidade semestral 2010+ | 2010–2026 | **PARCIAL** | Viável para MT/UF; ranking municipal não | Descritivo anual por UF |
| P1-07 Milho × etanol | ANP matéria-prima etanol mensal 2017+; LSPA/CONAB produção | 2017–2026 | **VIÁVEL** | Processamento observado por UF ÷ produção estimada da safra, com rótulo | Implementar descritivo |
| P1-08 Soja × esmagamento | IMEA parado 2023-09; ABIOVE nacional ok | — | **PARCIAL** | Só nacional como contexto; estadual adiado | Depende do conserto do IMEA |
| P1-09 Fertilizantes × grãos | Secex importação 2010+; MDF-e fertilizante 2024-07+; ferrovia 2025+ | 2024-07+ | **PARCIAL** | Sinal de complementaridade, não oferta de retorno | Descritivo |
| P1-10 Exportação × mercado × frete | Secex 2010+; CEPEA prêmio/dólar 2016+; CBOT só 2026-11+ | 2016+ (sem CBOT) | **PARCIAL** | Usar CEPEA (prêmio, dólar) no lugar do histórico CBOT curto | Backfill CBOT diário (fonte sem custo) |

## 5. O que entra no planejamento (sem duplicar)

1. **P0-01 e P0-02:** implementar como consultas determinísticas (SQL/Python, sem IA) nas fichas existentes, com a saída na área interna do IVO. Nada no boletim antes dos gates G0–G4.
2. **Dependências de dados** (valem para várias propostas, por isso vêm primeiro):
   - o coletor IMEA de comercialização e colheita está parado desde 2023;
   - os históricos IMEA (preço/paridade por praça, frete de grãos, paridade MT, milho Sorriso) não têm 2024–2025: a planilha do datahub enviada cobre só jan–set/2023;
   - o PDF de fretes do Bruno vai só até jul/2026;
   - o backfill do CBOT diário está pendente.
3. **P0-03:** ficha nova; só entra em execução depois do item 2 e do cadastro região→ponto de chuva→rota.
4. **P0-06:** ficha nova; ranking bloqueado até completar distância, pedágio estadual e regra de pedágio do frete.
5. **P1-01 e P1-07:** descritivos viáveis, depois de P0-01 e P0-02.
6. **Restante:** fica como proposta (PARCIAL, INVIÁVEL ou BLOQUEADO), sem tarefa ativa.

**Custo:** zero adicional. Tudo usa dados que já estão no BigQuery, consultas com limite de bytes e nenhuma API paga.

## 6. Perguntas para o Bruno

1. ~~O frete do PDF inclui o pedágio?~~ **Respondido em 16/12/2026: sim, o frete informado já inclui o pedágio.** O P0-06 deduz o pedágio uma vez. Seguem bloqueadas a distância das 3 rotas novas e o pedágio estadual.
2. Pode enviar o PDF atualizado, com ago–dez/2026?
3. Para o P0-05, existe planilha IMEA de preço Sorriso posterior a set/2023?
