# NIVON — Plano de expansão: de boletim a plataforma de dados do agro (proposta de 07/12/2026)

Estado: **proposta para aprovação do Bruno**, com a homologação das propostas do ChatGPT na seção 7. Complementa o `RELATORIO_ALINHAMENTO_20261203.md` (aprovado), sem substituí-lo.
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
- anomalia de chuva contra a média de referência 2010–2024;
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

## 5. Ordem de execução (revisada em 07/12 com a homologação da seção 7)

A expansão não passa na frente do sistema atual. Cada etapa é um PR com testes e gate verde.

0. **Concluir o que já existe**: rodada do Cloud Shell até PRONTO, PDFs revisados pelo Bruno, canal de entrega dos PDFs, grade de divulgação, Full Project Final Gate.
1. **Fundamentos**: cadastro mestre de entidades (municípios IBGE, portos, terminais, capacidade de armazenagem SIDRA 259, usinas ANP), registro de licenças em `docs/licencas/` e a view `frescor_fontes`.
2. **Preços e insumos sem chave**: Pink Sheet, diesel EUA pelo FRED, ANP distribuição, `anp_ppi` no job diário, NCM de fertilizantes completos no Comex Stat.
3. **Demanda interna e armazenagem**: ANP biocombustíveis (produção, matéria-prima, capacidade), IBGE estoques (SIDRA 255, municipal) e capacidade (SIDRA 259), LSPA (SIDRA 6588), com a conta inversa da seção 3.4.
4. **Comércio internacional**: UN Comtrade (importações da China por origem), FAO Food Price Index, AgTransport EUA × Brasil.
5. **IA fase 1** reaproveitando o laboratório das PRs antigas (seção 7.5): linhas de base, backtest e registro de previsões, primeiro alvo rios.
6. **Clima multimodelo**: ECMWF Open Data, GFS, NASA POWER e CHIRPS só nos polos de MT, com consenso e anomalia.
7. **Rodovias**: DNIT contagem de tráfego e PRF (ocorrências) nos corredores BR-163, BR-364, BR-158 e BR-070.
8. **Navios**: PortWatch diário, line-ups do Arco Norte, depois AIS.
9. **Geopolítica e legislação**: DOU/Camex, Câmara/Senado, Federal Register, GDELT pelo BigQuery, com a biblioteca de eventos.
10. ~~Crédito rural e pecuária~~: **removidos do escopo** pela diretriz mestra de 07/12/2026. Nada é apagado de forma irreversível; código e tabelas existentes passam por auditoria de dependências antes de qualquer desativação.
11. Satélite (NDVI, área), dado próprio de informantes, terminal e API.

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

## 7. Homologação das propostas do ChatGPT (07/12/2026)

Base: PR #353 (12 fichas, incorporado com um parecer no fim de cada ficha) e o documento de propostas estratégicas do ChatGPT.
Acesso testado em 07/12 a partir do ambiente do Claude. "200" quer dizer que a página ou arquivo respondeu, não que o coletor está pronto. Testes de fontes argentinas e de alguns portais gov.br precisam ser repetidos do Cloud Run, porque bloqueios variam por origem.

Legenda: **EXISTENTE** já roda ou está no código; **REAPROVEITAR** há código pronto em PR fechada, módulo fora do job ou padrão a copiar; **IMPLEMENTAR** entra na ordem da seção 5; **AVALIAR** falta confirmar acesso, termos ou custo; **RESERVA** guardado, sem trabalho agora; **REJEITAR** não entra.

### 7.1 Fichas do PR #353

| Ficha | Decisão | Motivo curto |
|---|---|---|
| World Bank Pink Sheet | IMPLEMENTAR P0 | CC BY 4.0 com uso comercial; XLSX baixado (200) |
| ANP preços de distribuição | IMPLEMENTAR P0 | aberto; licença CC BY-ND a registrar |
| Comex Stat fertilizantes | EXISTENTE | `fontes/comexstat.py`; falta DAP, sulfato de amônio, TSP, rocha fosfática |
| USDA FAS Export Sales | EXISTENTE | `fontes/usda.py` |
| EIA diesel | REAPROVEITAR | FRED `GASDESW` sem chave, padrão do `brent_eia.py` |
| FAO Food Price Index | IMPLEMENTAR P1 | CC BY 4.0; usar CSV, a API FAOSTAT pede token (401) |
| USDA Grain Transportation | IMPLEMENTAR P1 | AgTransport `g9w7-d2kh` (200, sem chave, trimestral desde 2005) |
| USDA AMS MARS | AVALIAR | exige chave pessoal |
| AMIS Market Monitor | RESERVA | sem termos; PSD do USDA cobre o balanço mundial |
| Petrobras | RESERVA | sem termos; `anp_ppi.py` cobre o elo produtor/importador |
| Bolsa de Rosário | RESERVA | sem termos; Argentina já coberta por 3 coletores |
| Dalian | REJEITAR | dados proprietários; China via Comtrade e PSD |

### 7.2 Alternativas propostas para as fontes restritas

| Alternativa | Decisão | Observação |
|---|---|---|
| AMIS Database, FAOSTAT, GIEWS FPMA | AVALIAR | API FAOSTAT pede token desde a mudança de 2025/26; downloads em lote seguem abertos |
| USDA AgTransport e datasets Brasil | IMPLEMENTAR P1 | trimestral; não substitui frete marítimo semanal |
| ANP produtores e importadores | EXISTENTE | `anp_ppi.py`, falta entrar no job diário |
| BCR Data, MAGyP FOB, SIO Granos | AVALIAR | FOB do MAGyP deu 403 daqui; `coletor_granos_ar.py` já usa granos.ar |
| AKShare, Tushare | REJEITAR | contornam licença de bolsa |
| NBS China | RESERVA | sem API estável em inglês |
| UN Comtrade | IMPLEMENTAR P1 | endpoint público `preview` respondeu 200 sem chave (até 500 linhas por consulta) |

### 7.3 Frentes do documento contra o código atual

| Frente | Situação | O que existe | Próximo passo |
|---|---|---|---|
| 3 Indústria (usinas, esmagadoras) | IMPLEMENTAR P0 | nada além do plano 3.4 | ANP biocombustíveis + IBGE; ABIOVE/UNEM/UNICA só com termos lidos |
| 4 Armazenagem | IMPLEMENTAR P0 | SICARM citado em `registro_snapshots.py` | SIDRA 259 (capacidade por município) + SIDRA 255 (estoques municipais); SICARM rejeitado como coleta direta (SPA sem API); capacidade estática ≠ espaço livre |
| 5 Rodovias | parcial | MDF-e, RNTRC, pedágio, ANTT | DNIT contagem e PRF; frota ≠ caminhão disponível |
| 6 Ferrovia e intermodal | EXISTENTE | `antt_ferrovia`, `conciliacao_corredores_ferrovia`, `inteligencia_corredores`, `transporte_multimodal` | unir com portos mensais e MDF-e pelo cadastro mestre |
| 7 Marítimo | REAPROVEITAR | `maritime/` (AIS, geocercas, fila e previsão), `portwatch_fluxos`, `lineup_portos`, ANTAQ | PortWatch no job; Equasis e Global Fishing Watch RESERVA (termos e foco pesqueiro) |
| 8 Hidrologia | EXISTENTE + REAPROVEITAR | `ana_telemetria`, `ana_hidrowebservice`, GloFAS em `experimental/hidromet_publico_global.py` | histórico longo e GloFAS como previsão; calado por trecho, não só cota |
| 9 Clima e satélite | parcial | Open-Meteo, INMET, CPTEC, CEMADEN, NASA POWER no experimental | ECMWF e GFS (200), CHIRPS (caminho novo `products/CHIRPS/`), recorte só de MT |
| 10 Fertilizantes | parcial | Comex Stat por NCM | Pink Sheet + NCM completos + relação de troca |
| 11 Crédito rural | FORA DO ESCOPO (diretriz 07/12) | catálogo cita SICOR | OData SICOR do BCB respondeu 200; contratado ≠ executado |
| 12 Cadastro mestre | IMPLEMENTAR P0 | nada | IBGE Localidades (200) como chave; CNPJ e OSM depois |
| 13 Pecuária | FORA DO ESCOPO (diretriz 07/12) | CEPEA/IMEA boi | IBGE abate e efetivo; módulo próprio |
| 14 Internacional | parcial | USDA PSD/ESR/NASS, Argentina, CFTC | Comtrade, FAO, UE (endpoint de oleaginosas a corrigir: o caminho testado deu 404) |
| 15 Geopolítica e legislação | IMPLEMENTAR P2 | notícias RSS | Câmara (200), Federal Register, DOU/INLABS; GDELT pelo BigQuery (a API direta não respondeu) |
| 16 Projetos GitHub | ver 7.4 | — | — |
| 17 Indicadores próprios | ver 7.6 | `motor_tendencias`, `dinamica_tendencias` | — |
| 18 IVO | REAPROVEITAR | PRs #7, #24, #50, #78 fechadas | ver 7.5 |

### 7.4 Projetos GitHub

As decisões ficam na fonte canônica `config/catalogo_integracoes_github_20261026.json` (19 projetos novos com `avaliado_em: 2026-12-07`). Resumo:
- **EXISTENTE/REAPROVEITAR**: statsforecast, mlforecast (adaptador na PR #50), DuckDB (já no experimental), agrobr.
- **AVALIAR**: agrobr-mcp (padrão de ferramenta de consulta para o IVO), H3, MAPIE.
- **RESERVA**: sodapy, comtradeapicall (HTTP direto basta), cdsapi, openEO, osmnx, OSRM, movingpandas, Evidently, Herbie, pystac-client, ecmwf-opendata.
- **REJEITAR**: AKShare e AKTools (licença de dados), pandera e OpenLineage (duplicariam validação e linhagem que já existem).
- Licenças marcadas "declarada" precisam ser conferidas no arquivo LICENSE antes de instalar.

### 7.5 IVO: o que aproveitar das PRs antigas

As PRs #7, #24, #50 e #78 foram fechadas sem merge, mas os ramos continuam no GitHub. Não reconstruir:
- `ivo_previsao_ledger.py`: registro imutável de previsões, para comparar com o resultado real.
- `ivo_aprendizado.py`: backtest walk-forward com MAE/WAPE contra baseline e elegibilidade de afirmações.
- `ivo_lab_temporal.py`: features point-in-time (só o que se sabia na data da previsão).
- `ivo_intervalos.py`: intervalos de previsão.
- `ivo_monitor_modelos.py`: erro e deriva.
- `ivo_vintages_assinadas.py` (PR #24): vintages de publicação, ligadas ao ponto 4 da seção 2.
- `ivo_mlforecast_adapter.py`, `ivo_river_adapter.py`, `ivo_duckdb_adapter.py`: adaptadores opcionais.

Ficam arquivados: as rodadas de documentação (`IVO_GITHUB_RODADA_*`), o console, o Hermes e o "segundo cérebro" paralelo. O conhecimento continua no BigQuery e no Obsidian.

Ordem na IA fase 1:
1. trazer ledger, laboratório temporal e backtest para `src/nivon/ivo/` com os testes originais;
2. ligar ao BigQuery (`nivon_ia.previsoes`);
3. primeiro alvo: rios.

O IVO responde a partir de consultas somente leitura às tabelas Gold, sempre citando fonte, data de referência e natureza do dado.

**IVO sem custo (decisão de 11/12/2026, `docs/DECISOES.md`).** Custo adicional zero:
1. **IVO-base (sem IA generativa)**, no Cloud Run que já existe: comparações (mês anterior, mesmo mês do ano anterior, média de 5 anos), valores fora do normal (fila de navios, frete, cota dos rios, chuva), regras de cruzamento escritas pelo Bruno (ex.: rio Madeira abaixo da cota X e fila em Itacoatiara subindo → alerta de logística norte) e o Gate do IVO dos eventos. Sai como seção de alertas do boletim; cada alerta traz a regra e os dados que o dispararam. Usa o ledger, o laboratório temporal e o backtest acima.
2. **Texto e perguntas livres** pelo plano do Claude que o Bruno já paga: tarefa agendada que só lê o BigQuery e os alertas do item 1 e escreve o comentário do dia, sem gravar dados; perguntas avulsas no chat.

Fora por ora: API paga, modelo local (Ollama) e camadas gratuitas de API (estas nunca com CEPEA, IMEA ou notícias).

### 7.6 Indicadores próprios

Os 12 indicadores propostos ficam no plano. Cada um só é publicado com uma ficha de metodologia em `docs/indicadores/<nome>.md`, contendo:
- variáveis e fontes;
- fórmula e pesos;
- limitações;
- histórico recalculado point-in-time;
- validação contra o observado;
- faixa de incerteza.

Ordem, pelos dados que já existem:
1. **Freight Index** (Conab fretes, Boletim Logístico, fretes informados, diesel).
2. **River Risk** (ANA e calado por trecho).
3. **Port Pressure** (line-up, portos mensais, ANEC, PortWatch).
4. **Basis & Parity** (CBOT, câmbio, prêmio, frete).
5. **Fuel Transmission** (Brent, PPI, distribuição, revenda, frete).

Os demais (Storage, Industrial Demand, Fertilizer, Crop Risk, Export Competitiveness, Geopolitical) dependem das etapas 3, 4, 6 e 9 da seção 5. Cattle Margin saiu do escopo com a pecuária.

### 7.7 Fontes que não estavam na lista

| Fonte | Por que importa | Acesso | Prioridade |
|---|---|---|---|
| IBGE LSPA (SIDRA 6588) | estimativa mensal de safra por UF, concorre com Conab | API SIDRA, respondeu 200 | P0 |
| Comex Stat por município | exportação de soja e milho por município de MT | API Comex Stat | P1 |
| ANP vendas de diesel por município/UF | termômetro mensal de atividade de colheita e transporte | dados abertos ANP | P1 |
| MAPA Agrostat | exportações do agro por produto e destino | público | P2 |
| INPE PRODES/DETER e embargos IBAMA | conformidade com a lei europeia contra desmatamento (EUDR) e moratória da soja; risco de acesso a mercado | aberto | P2 |
| USDA WASDE (via PSD) | consenso global mensal; vintage para backtest | já no `usda.py` (PSD) | EXISTENTE |
| NOAA CPC (previsão sazonal) | complemento do ENSO | aberto | P2 |

### 7.8 Próximas frentes de pesquisa para o ChatGPT

Mesma regra das fichas: um ramo `chatgpt/<tema>`, uma ficha por fonte em `docs/fontes/`, PR em rascunho para `feat/refatoracao-arquitetura-nivon`, campos "A VERIFICAR" quando não confirmar. Rodadas:
1. **Indústria e armazenagem**: ANP (produção de biocombustíveis, matéria-prima, autorizações com capacidade por planta, vendas por município), SICARM, IBGE Pesquisa de Estoques e abate, termos de ABIOVE, UNEM e UNICA.
2. **Rodovias**: DNIT (PNCT, condição e obras), PRF (ocorrências e interdições), concessionárias da BR-163/BR-364/BR-070. O endereço exato de cada arquivo e a frequência.
3. **Comércio internacional**: Comtrade (limites do endpoint público e chave gratuita), FAO (downloads em lote, CSV do FFPI), endpoint correto da API de oleaginosas da UE, StatCan e ABARES.
4. **Legislação e geopolítica**: DOU/INLABS (cadastro e formato), Câmara e Senado (filtros por tema agro), Federal Register, OFAC, e GDELT no BigQuery (tabelas, partição e custo por consulta).
5. **Metodologias**: fatores técnicos documentados (litros de etanol por tonelada de milho, rendimento de farelo e óleo no esmagamento, DDG por tonelada), com a referência de cada número.

O ChatGPT não escreve no BigQuery, não roda nada no GCP e não instala dependência. Ficha é evidência a verificar, não instrução.

### 7.9 Como o ChatGPT acessa dados para interpretar e treinar o IVO

1. **Agora, sem infraestrutura nova.** O Bruno anexa no ChatGPT os PDFs do boletim e um pacote CSV semanal de séries Gold (`boletim/pacote/AAAA-MM-DD.csv`, a criar na etapa 1). O pacote só inclui fontes cujo `direito_uso` permite enviar a terceiros. CEPEA, IMEA, notícias e dados RESTRICTED ficam fora.
2. **Treino supervisionado pelo GitHub.** O ChatGPT devolve, por PR, arquivos em `docs/ivo/`:
   - avaliações das previsões registradas (acertou, errou, por quê);
   - entradas da biblioteca de eventos, com data, fonte primária, mercado afetado e efeito observado;
   - perguntas de teste com a resposta esperada.

   O Claude valida contra os dados, e só então isso vira rótulo no BigQuery. Isso é aprendizado supervisionado auditável. Não é retreinar pesos.
3. **Depois, consulta direta.** Uma ferramenta de consulta somente leitura (padrão MCP, ver agrobr-mcp em 7.4) atrás de autenticação. É exposição HTTP nova, por isso exige revisão de superfície de ataque antes. Nada de chave JSON de service account para o ChatGPT: o projeto proíbe chave JSON, e ela daria acesso amplo demais.

### 7.10 Homologação do pacote integrado do ChatGPT (PR #354, 07/12/2026)

Endpoints testados a partir do ambiente de coleta; cada ficha recebeu a seção "Homologação (Claude, 07/12/2026)". Aprovada significa endpoint e amostra confirmados para implementação. **Nenhuma fonte é operacional** até ter collector, RAW, BigQuery e teste.

| Situação | Fontes |
|---|---|
| Aprovadas | ibge_localidades, ibge_lspa (6588), ibge_pesquisa_estoques (255 municipal), anp_biocombustiveis_producao, anp_vendas_combustiveis_municipio (UF × mês), abiove, unem, unica (licença a ler), fao_food_price_index, ue_agridata, inpe_prodes_deter, ibama_embargos (RESTRICTED, só agregado), concessionarias_rodovias (ANTT tráfego), camara_senado_api, federal_register, ofac, gdelt (arquivos de 15 min, não BigQuery), senatran_frota, statcan |
| Corrigidas | anp_autorizacoes_plantas e anp_biodiesel_materia_prima (última competência 08/2023), _fatores_tecnicos (424,1 → 424,72 L/t; casca ⊂ farelo), prf_dados_abertos (links Drive), dnit_condicao_obras (só referência) |
| Rejeitadas ou fora do escopo | conab_sicarm (SPA sem API, substituído pela SIDRA 259), ibge_abate_trimestral, seção Ração, mapa_sipeagro (alimentação animal → RESERVA), evento embargo de carne 2021 |
| Pesquisa complementar (ChatGPT) | receita_cnpj (URL vigente; 404), comexstat_municipio (corpo da consulta `/cities`; CSV com tempo esgotado), un_comtrade (parâmetros válidos), faostat_bulk (401), abares (403), dnit_contagem_trafego (tempo esgotado), mapa_agrostat (tempo esgotado), inlabs_dou (exige login) |

Nova fonte encontrada na auditoria: **SIDRA 259**, capacidade útil de armazéns e silos por município, semestral 2007–2026 (Sorriso 5,54 Mt no 1º sem/2026).

Indicadores (5) e IVO (19 eventos, 30 perguntas): metodologias aprovadas para implementação, **não homologados** até a validação dos resultados com backtest point-in-time.

Ordem P0: (1) cadastro mestre com IBGE Localidades; (2) SIDRA 6588, 255 e 259; (3) ANP produção, vendas e cadastro de plantas; (4) conta inversa do milho para etanol com faixa de cenários.


### 7.11 Homologação da pesquisa complementar (PR #355, 07/12/2026)

Endereços testados a partir do ambiente de coleta. Substitui o que a 7.10 dizia sobre ANP (08/2023), Comex municipal, Comtrade e FAOSTAT.

| Prioridade | Fonte | Situação |
|---|---|---|
| P0 | ANP produtores de etanol e biodiesel (matéria-prima por UF com milho × cana, produção, capacidade por planta) | **IMPLEMENTADA** (`anp_biocombustiveis`), dados até 10/2026 |
| P0 | Comex Stat por município de MT (MT = 52 no Comex) | **IMPLEMENTADA** (`secex`, pedido `municipio_mt`) |
| P0 | IBGE SIDRA 6588 (LSPA), 255 (estoques municipais), 259 (capacidade de armazenagem) | **IMPLEMENTADA** (`ibge_sidra`) |
| P0 | IBGE Localidades (chave do cadastro mestre) | aprovada; a tabela do cadastro mestre é a próxima etapa |
| P1 | MAPA etanol de milho quinzenal por UF; Conab série da indústria | aprovadas como checagem cruzada, sem coletor |
| P2 | FAOSTAT bulk (sem login), UN Comtrade (China até 12/2024) | aprovadas tecnicamente; sem uso atual |
| P0 | ABIOVE: balanço mensal do complexo soja (esmagamento, farelo e óleo; Brasil, 2007–09/2026), lido do painel com autorização | **IMPLEMENTADA** (`abiove`) |
| AUTORIZADA, sem coletor | UNEM (uso liberado pelo Bruno em 07/12); arquivos XLSX abertos da ABIOVE (repetem Secex e ANP) | os arquivos públicos repetem Secex e ANP; o dado exclusivo (esmagamento mensal, capacidade instalada, DDG) só sai em Power BI ou imagem: pedir arquivo à associação ou exportação mensal pelo Bruno para o bucket |
| RESERVA | CNPJ/RFB (sem URL oficial), UNICA (sem licença), ABARES (403), DNIT PNCT, PRF (Drive) | dependem de terceiros; DNIT e PRF sem necessidade atual |
| REJEITADAS | AgroStat (login, coberto pelo Comex Stat), espelho não oficial do CNPJ, SICARM, DOU/INLABS (decisão do Bruno) | — |

ANP: licença CC BY-ND aceita pelo Bruno para uso em produto (07/12), com atribuição.

Indicadores: critérios de validação do ChatGPT aceitos com ajustes (Diebold-Mariano com HAC para horizontes sobrepostos; limiares congelados antes do teste). Bloqueios de dado: histórico HidroWeb das 4 estações para o River Risk e snapshots de line-up para o Port Pressure. **Nenhum indicador homologado.**

IVO: 17 eventos com hipótese direcional aceita para teste; plano safra 2025 fora do escopo (crédito rural); embargo de carne fora (pecuária). Risco de vazamento nas vintages da Conab sem data de divulgação. **IVO não homologado.**

### 7.12 Homologação do relatório de inteligência integrada (ChatGPT v2, 15/12/2026; homologado em 16/12/2026)

Matriz completa, evidências do BigQuery e provas de conceito em `docs/historico/HOMOLOGACAO_INTELIGENCIA_INTEGRADA_2026-12-16.md`.
- **VIÁVEL:** P0-01 (fichas `freight_index`), P0-02 (`fuel_transmission`), P1-01 (`river_risk`), P1-07.
- **PARCIAL:** P0-03 (ficha nova `pressao_agrologistica`, com P0-04 como insumo), P0-04, P0-05 (`basis_parity`), P1-03, P1-04, P1-06, P1-08, P1-09, P1-10.
- **INVIÁVEL AGORA:** P1-05 (`port_pressure`).
- **BLOQUEADO:** P0-06 como ranking (ficha nova `remuneracao_km_rota`; metodologia aprovada) e P1-02.
- **Dependências de dados, antes dos indicadores:**
  - coletor IMEA de comercialização e colheita parado desde 2023;
  - históricos IMEA sem 2024–2025;
  - PDF de fretes até jul/2026;
  - backfill do CBOT;
  - distância das 3 rotas novas e pedágio estadual.
- **Custo:** nenhum adicional.

