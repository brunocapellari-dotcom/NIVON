# NIVON — Plano de expansão: de boletim a plataforma de dados do agro (proposta de 07/12/2026)

Estado: **proposta para aprovação do Bruno**. Complementa o `RELATORIO_ALINHAMENTO_20261203.md` (aprovado), sem substituí-lo.
Toda fonte nova segue o padrão atual: adaptador em `src/nivon/fontes/`, catálogo `config/fontes.yaml`, testes com fixture sintética, fail-closed, `natureza` explícita e conteúdo externo tratado como `UNTRUSTED_EXTERNAL`.

Termos de uso marcados com **(verificar termos)** ainda não foram lidos por completo. Nenhuma dessas fontes entra em produto externo antes de a licença estar registrada em `docs/licencas/`.

## 1. Onde estamos

- 28 fontes no catálogo e cerca de 30 coletores no job das 06h40. Os relatórios saem em HTML e PDF.
- Já existem: mercado (CBOT/ICE/B3/câmbio/Brent), Conab (safra, fretes, preços, oferta e demanda, insumos MT, Boletim Logístico), Secex, ANEC, line-up dos portos, Santos e Paranaguá mensais, ANTT (ferrovia e MDF-e), ANP diesel, ANA rios, Open-Meteo, ENSO, CFTC, USDA, Argentina, notícias.
- Já existe no código, mas fora do job diário: AIS (`src/nivon/maritime/`: assinatura aisstream, geocercas, fila e previsão de fila), PortWatch do FMI (`portwatch_fluxos.py`), INMET (`inmet_*`), CPTEC (`cptec_previsao_brasilapi.py`), CEMADEN (`experimental/cemaden_ped.py`), ANP PPI (`anp_ppi.py`).
- Não existe ainda: IA de previsão (só o plano 6.4 do alinhamento), cadastro mestre de entidades, API/terminal de consulta, calendário de divulgações.

## 2. Lacunas estruturais (antes de mais fontes)

1. **Cadastro mestre de entidades** (`nivon_core.entidades`). Município com código IBGE, praça, porto/terminal, usina, rota, estação. Sem isso as fontes não se cruzam: o Boletim Logístico escreve "SORRISO (MT)", o Frete.txt usa o código 5107925, o IMEA usa o nome da praça.
2. **Registro de licença por fonte.** Campo `direito_uso` já existe. Falta o texto da licença e a decisão de uso comercial. Hoje CEPEA, IMEA, Open-Meteo (gratuito só para uso não comercial) e notícias **não** podem ir para produto pago.
3. **Freshness e qualidade visíveis.** Implementar a view `nivon_core.frescor_fontes` (seção 6.5 do alinhamento) e um relatório semanal de saúde.
4. **Point-in-time.** Guardar a safra de cada publicação: vintage, `data_publicacao` e a estimativa da Conab/USDA mês a mês. Sem isso, o backtest da IA vaza informação do futuro.
5. **Camada de consulta.** Tabelas Gold no BigQuery por tema (preços, fretes, safra, clima, logística), depois API e terminal.

## 3. Frentes pedidas

### 3.1 Geopolítica e política que mexem no agro

| Fonte | O que dá | Acesso |
|---|---|---|
| GDELT 2.0 (dataset público no BigQuery `gdelt-bq`) | eventos e tom da mídia global por país e tema (China, EUA, Rússia/Ucrânia, Argentina; tarifas, sanções, greves, clima extremo) | aberto; consultar só partições recentes e colunas filtradas para caber na cota grátis |
| Diário Oficial da União (INLABS / Imprensa Nacional) | resoluções Gecex/Camex (tarifas, antidumping, fertilizantes), Plano Safra, portarias MAPA | aberto (cadastro gratuito no INLABS) |
| Câmara e Senado (APIs de dados abertos) | projetos de lei do agro, tramitação, votações | aberto |
| Federal Register (API) e USTR | tarifas e medidas comerciais dos EUA | aberto |
| USDA FAS GAIN | relatórios dos adidos agrícolas por país (China, Argentina, UE) | aberto |
| OFAC / sanções UE | sanções que afetam fertilizantes (Rússia/Belarus) | aberto |

Saída: índice NIVON de risco político-comercial por tema, com natureza `sinal_qualitativo` e `inferido`. Alertas no boletim quando um tema muda de patamar.

### 3.2 Preços globais (grãos, insumos, diesel, fertilizantes)

| Fonte | O que dá | Acesso |
|---|---|---|
| Banco Mundial Pink Sheet (mensal) | ureia, DAP, cloreto de potássio, TSP, rocha fosfática, grãos, óleos | aberto, CC BY 4.0 |
| FAO Food Price Index e AMIS Market Monitor | índices globais e balanço mundial | aberto |
| FAO GIEWS FPMA | preços domésticos de grãos por país | aberto |
| USDA AMS Market News (MARS API) | preços físicos EUA; *Grain Transportation Report* semanal com frete marítimo Brasil→China | aberto (chave gratuita) |
| USDA FAS Export Sales (semanal) e PSD | vendas externas dos EUA por destino; balanços por país | aberto |
| Bolsa de Comércio de Rosário | preços pizarra e indicadores argentinos | público **(verificar termos)** |
| Dalian / Zhengzhou | farelo e óleo de soja e milho na China | público **(verificar termos)** |
| Petrobras (preço às distribuidoras) e ANP (distribuição, revenda; PPI já no repo) | diesel e gasolina por elo da cadeia | aberto |
| EIA (diesel EUA, estoques) | referência internacional de diesel | aberto |
| Comex Stat (já temos importação de fertilizantes) | volume e preço médio importado por NCM/porto | aberto |

Fora de alcance gratuito: Argus, CRU, ICIS, índice Baltic (pagos). A alternativa aberta é o preço médio de importação do Comex Stat combinado com a Pink Sheet.

### 3.3 Clima robusto

| Fonte | O que dá | Acesso |
|---|---|---|
| INMET (estações automáticas, BDMEP) | observado oficial, histórico longo | aberto (`inmet_*` já no repo) |
| INPE/CPTEC | previsão numérica regional (Eta/BAM), queimadas | aberto |
| ECMWF Open Data (IFS 0,25°) | melhor previsão global de médio prazo, até 15 dias | aberto, CC BY 4.0 |
| NOAA GFS (NOMADS) e GEFS (ensemble) | previsão e incerteza por membro do ensemble | aberto |
| CHIRPS (UCSB) | chuva diária por satélite desde 1981, base para anomalias | aberto |
| NASA POWER | radiação, temperatura e umidade diárias desde 1981 | aberto |
| ERA5 / C3S sazonal (Copernicus CDS) | reanálise histórica e previsão sazonal | cadastro gratuito, uso comercial com atribuição |
| SMAP / MODIS NDVI / Sentinel-2 | umidade do solo e vigor da lavoura | aberto (cadastro NASA/Copernicus) |
| CEMADEN, ANA | alertas, pluviômetros, rios | aberto |

Saídas:
- consenso de previsão (ECMWF + GFS + CPTEC) por polo produtor, com faixa de incerteza;
- anomalia de chuva contra a normal 1991–2020;
- graus-dia;
- risco climático por fase da cultura.

O Open-Meteo continua só para uso interno; o produto externo usa os dados brutos.

### 3.4 Usinas e demanda interna (conta inversa)

| Fonte | O que dá |
|---|---|
| ANP: produção de etanol e biodiesel por UF e mês; autorizações com capacidade por planta; matéria-prima do biodiesel | aberto |
| Abiove: processamento, capacidade instalada por UF, balanço soja | público **(verificar termos)** |
| Conab: cana, "milho para etanol" no balanço | aberto |
| UNEM / UNICA | etanol de milho e cana | público **(verificar termos)** |
| IBGE SIDRA: abate trimestral, estoques semestrais, LSPA | aberto |
| Conab SICARM | armazéns e capacidade estática por município | aberto |
| MAPA (SIPEAGRO) | estabelecimentos registrados | aberto |

Conta inversa, com natureza `estimado` e fator documentado:
- milho para etanol = etanol de milho produzido × ~2,3–2,4 t/m³, com DDG como coproduto;
- esmagamento de soja = farelo (produção ≈ exportação Secex + consumo interno) ÷ ~0,78, conferido com óleo e biodiesel;
- ração = abate IBGE × conversão alimentar por espécie.

Resultado: demanda interna mensal por UF, que é o elo que falta no balanço de oferta e demanda de MT.

### 3.5 Sinal antecipado de navios

Dá para fazer: a base já existe no código. Em três passos:
1. **PortWatch diário** (aberto): chamadas e volume estimado por porto brasileiro, com atraso de poucos dias.
2. **Line-ups** de mais portos: Itaqui, Vila do Conde/Barcarena, Santarém, São Francisco do Sul, Rio Grande. Os parsers vêm do AgroLogMT, previstos no alinhamento.
3. **AIS** com geocercas de fundeio e berço:
   - quantos graneleiros Panamax/Supramax estão vindo em lastro;
   - ETA;
   - formação de fila, que dá sinal de 1 a 4 semanas para prêmio, frete e embarque.

aisstream.io é gratuito com chave **(verificar termos de uso comercial)**. Spire, Kpler e MarineTraffic são pagos.

### 3.6 Modelos estatísticos robustos

Ordem proposta:
1. Linhas de base para todo alvo: sazonal ingênuo, ETS e ARIMA (`statsforecast`, já no extra `forecast`). Todo modelo novo precisa ganhar delas.
2. LightGBM com quantis p10/p50/p90 e features do Feature Store, sempre point-in-time.
3. Backtest walk-forward com métricas MASE, cobertura do intervalo e CRPS. Campeão/desafiante. Registro do modelo e da versão em `nivon_ia.previsoes`.
4. Modelos de domínio:
   - paridade de exportação (CBOT × câmbio − fobbings − frete) contra basis por praça;
   - produtividade (clima + NDVI);
   - balanço de oferta e demanda MT;
   - fila portuária.
5. Monitoramento de drift e de erro realizado, publicado no boletim como "quanto o modelo errou".

Primeiro alvo: risco logístico pelos rios (histórico ANA longo). Depois paridade/basis, depois frete por rota.

## 4. Como chegar a "Safras & Mercado" e a "Bloomberg do agro"

O diferencial deles não é só agregar dados públicos. É dado próprio e análise. O caminho:

1. **Dado público melhor tratado que o deles**: tudo num lugar, com lineage, vintage, cruzado por entidade, com frescor visível. Já é a base do NIVON.
2. **Dado próprio** (`negociado_autorizado`): rede de informantes como cooperativas, corretoras, transportadoras, tradings e armazéns. Formulário ou WhatsApp semanal para preço de balcão, frete fechado e prêmio, com anonimização e consentimento. O `fretes_informados` já é o embrião.
3. **Indicadores NIVON próprios**: índice de frete MT, paridade e basis por praça, índice de fila portuária, balanço MT mensal, risco climático por polo, risco político-comercial.
4. **Satélite**: área plantada e vigor (Sentinel-2/MODIS) antes da Conab.
5. **Entrega tipo terminal**:
   - busca por série;
   - gráfico com comparação de anos;
   - alertas por limite;
   - calendário de divulgações com consenso esperado;
   - API;
   - boletins PDF por perfil (produtor, trading, transportadora).

## 5. Ordem sugerida (um PR por etapa, gate verde em cada)

1. Cadastro mestre de entidades + registro de licenças + `frescor_fontes`.
2. Preços globais e insumos: Pink Sheet, FAO/AMIS, Petrobras/ANP distribuição, USDA Export Sales e Grain Transportation Report.
3. Clima robusto: ECMWF Open Data + GFS + CHIRPS + INMET no job, com consenso e anomalia por polo.
4. Usinas e demanda interna: ANP etanol/biodiesel + Abiove + IBGE, com a conta inversa.
5. IA fase 1: linhas de base + LightGBM para risco logístico, com backtest.
6. Navios: PortWatch diário + line-ups do Arco Norte, depois AIS.
7. Geopolítica: GDELT + DOU/Camex + GAIN, com índice de risco.
8. Dado próprio (informantes) e terminal/API.

## 6. Divisão de trabalho entre agentes (economia de tokens)

- **ChatGPT**: pesquisa de fontes. Uma "ficha de fonte" por fonte em `docs/fontes/<fonte>.md`:
  - URL oficial;
  - formato e frequência;
  - histórico disponível;
  - termos de uso com trecho e link;
  - exemplo de campos.

  Também revisão de texto dos relatórios. Não escreve dado no BigQuery e não roda nada no GCP.
- **Claude Code**: implementação do adaptador a partir da ficha, testes, CI, comando do Cloud Shell, análise dos prints.
- **Codex**: revisão independente de diff nas mudanças materiais.
- O GitHub é o ponto de sincronização. Ficha de fonte é evidência a verificar, não instrução.
