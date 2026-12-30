# Mapa Logístico e Inteligência de Transporte — Fase 1 (viabilidade)

Status: **Proposto**. Nada aqui está implementado no NIVON nem publicado. Prova de conceito feita só no container de desenvolvimento, sem custo e sem gravar em nuvem.

Origem do pedido: documento "MISSÃO — NIVON Mapa Logístico e Inteligência de Transporte", enviado pelo Bruno em 16/12/2026. O documento é especificação externa; os nomes de ferramentas citados nele são candidatos, não decisões.

## 1. Resumo para decisão

| Pergunta | Resposta curta | Evidência |
|---|---|---|
| Dá para rotear caminhão sem serviço pago? | **Sim.** O Valhalla (licença MIT) com o mapa do OpenStreetMap (ODbL) roteou os 10 corredores para auto, bitrem de 7 eixos e rodotrem de 9 eixos, levando de 0,1 a 0,8 s por rota | seção 3 |
| A rota sai igual à que o caminhão usa? | **Ainda não.** O caminho "mais rápido" sai de Sorriso pela MT-242/MT-140 e evita a BR-163. Precisa de calibração por corredor: pontos de passagem e preferência por rodovia federal. A mesma correção já foi feita em 03/12 para o pedágio (DECISOES) | seção 3.2 |
| Restrição de peso e altura funciona? | Funciona no motor, mas o OSM do Brasil tem pouca marcação de limite. Por isso 7 e 9 eixos deram a mesma rota entre si nos 10 corredores, e só diferiram do carro em Paranaguá e Santos. A diferença vem da tarifa e do piso, não do caminho | seção 3 |
| Pedágio automático na rota? | **Parcial.** A base aberta da ANTT (praças federais, com coordenada) cobre 289 praças, mas não traz tarifa e não tem praça estadual (SP/ARTESP, MS, MT estadual) | seção 4.4 |
| Piso mínimo ANTT próprio? | **Já existe** em `nucleo/referencias.py` + `config/fretes_rotas.yaml`, com a Portaria SUROC nº 22/2026 em vigor desde 30/09/2026. Falta só a conferência com a calculadora oficial em casos-teste | seção 5 |
| As 6 camadas têm fonte oficial? | Armazéns: sim (SICARM, mas só 7 UFs carregadas). PRF: parcial (172 postos da ANTT, só em rodovia concedida). Pedágio: parcial. Usinas, esmagadoras e terminais: sem coordenada pronta | seção 4 |
| Custo | Desenvolvimento: R$ 0. Operação estimada: abaixo de US$ 5/mês com o roteador em Cloud Run escalando a zero e os mapas-base em arquivo estático | seção 6 |
| Conflitos com decisões anteriores | 3 (seção 7). O principal: a regra "um terminal, nenhum segundo frontend", e o terminal ainda não existe | seção 7 |

**Recomendação:** aprovar a Fase 2 (base geográfica) e a calibração dos 10 corredores **dentro do terminal único**, sem tela antes do terminal (F2/F3/F5). A ordem é: base de dados → API de rota/piso/pedágio → tela.

## 2. Auditoria do que o NIVON já tem

| Ativo | Onde | Serve para o mapa? |
|---|---|---|
| Piso mínimo ANTT (CCD/CC de 6, 7 e 9 eixos, carga lotação, vigência) | `config/fretes_rotas.yaml` (`piso_antt`), `src/nivon/nucleo/referencias.py` (`piso_antt_rs_t`, `custos_rota`) | Sim, é o motor de cálculo. Reaproveitar, não reescrever |
| Pedágio por rota (praças Sem Parar CC BY 4.0 + tarifa por eixo das páginas ANTT das concessões) | `fretes_rotas.yaml` (`pedagio.pracas`), DECISOES 03/12 | Sim, como validação das praças detectadas no traçado |
| Distâncias das 9 rotas (OSRM público, centro a centro, ESTIMADO, 03/12) | `fretes_rotas.yaml` | Comparação com o novo motor (seção 3) |
| Armazéns SICARM com latitude/longitude validadas por UF | `src/nivon/fontes/conab_armazens.py`; BigQuery `CONAB_CADASTRO_ARMAZENS` | Sim, camada 4.1 |
| Cadastro agroindustrial MT (esmagadoras, etanol, biodiesel, corte de 500 t/d) | `config/cadastro_agroindustrial_mt.yaml` | Sim, mas **sem coordenadas** |
| Ferrovia por terminal (ANTT), MDF-e, diesel ANP, fretes informados/Conab/IMEA | coletores existentes | Painéis de resultado e futuros fretes por corredor |
| Mapas em SVG do boletim (`mapa_br.py`, `mapa_clima.py`) | `src/nivon/carga` | Não servem para mapa navegável; só como estilo |
| Tela web, roteador, tiles | — | **Não existe.** `src/nivon/terminal/` só tem `boletim.py`; o terminal está PENDENTE |

Nada no repositório duplica o que a missão pede como motor de rota ou mapa navegável. A parte de cálculo (piso e pedágio) já existe e deve ser a fonte canônica.

## 3. Prova de conceito do roteamento

Montagem: extrato do Brasil do OpenStreetMap (download.openstreetmap.fr, 2,35 GB, data de 11/12/2026); tiles do Valhalla 3.9.3 gerados em 12 minutos com 4 CPUs (9,6 GB em disco); coordenadas dos municípios pelo Nominatim, uma consulta por cidade, centro da cidade. Caminhão de 7 eixos: 57 t, 19,8 m, 4,4 m. De 9 eixos: 74 t, 30 m, 4,4 m. Script e resultado ficam fora do repo, no diretório temporário da sessão.

### 3.1 Resultado (centro a centro, classe ESTIMADO)

| Corredor | Valhalla, bitrem 7 eixos (km) | Tempo (h) | yaml OSRM 03/12 (km) | Praças federais ANTT no traçado |
|---|---|---|---|---|
| Sorriso → Rondonópolis | 595,6 | 8,6 | 612 | 1 (traçado pela MT-140, ver 3.2) |
| Sorriso → Dom Aquino | 487,2 | 7,0 | — | 0 |
| Sorriso → Itiquira | 729,9 | 11,9 | — | 2 |
| Sorriso → Alto Araguaia | 779,5 | 10,7 | — | 1 |
| Sorriso → Uberaba | 1.530,4 | 20,0 | 1.552 | 5 |
| Sorriso → Araguari | 1.401,1 | 18,6 | — | 5 |
| Sorriso → Paranaguá | 2.163,3 | 25,4 | 2.186 | 10 ou mais |
| Sorriso → Santos | 1.978,1 | 24,3 | 2.006 | 1 federal; as praças de SP são estaduais e não estão na base ANTT |
| Sinop → Itaituba (Miritituba) | 997,8 | 13,0 | 969 | 2 (Via Brasil BR-163) |
| Sapezal → Porto Velho | 952,0 | 12,2 | 949 | **7 (Nova 364, BR-364/RO)** |

O rodotrem de 9 eixos deu a mesma distância do bitrem em todos os corredores.

### 3.2 Achados

1. **A rota mais rápida não é a rota do caminhão de grão.** Para Sorriso → Rondonópolis e Sorriso → Santos, o motor sai pela MT-242 e pela MT-140/MT-344 e só pega a BR-163/364 perto de Rondonópolis. Isso explica a única praça detectada nesse trecho, enquanto o `fretes_rotas.yaml` lista as praças P6, P7 e P8 da BR-163. A correção é a mesma de 03/12: pontos de passagem por corredor (Lucas do Rio Verde, Nova Mutum, Jangada, Jaciara) e custo maior para rodovia estadual sem pavimento ou sem classificação. A comparação com o Qualp e com o trajeto real conhecido decide os pontos.
2. **Sapezal → Porto Velho tem pedágio.** A base ANTT mostra 7 praças ativas da concessão Nova 364 no traçado. O `fretes_rotas.yaml` diz "nenhuma praça na base" (Sem Parar em 03/12). **O pedágio dessa rota está desatualizado e precisa ser revisto antes de qualquer cálculo de custo.**
3. **Peso e altura quase não alteram a rota no Brasil**, porque o OSM tem pouca tag de limite. A restrição existe no motor e passa a valer quando houver dado: pontes, balsas, limites municipais.
4. **Desempenho:** cerca de 0,1 a 0,8 s por rota com o mapa inteiro do Brasil carregado. Cabe em consulta interativa.

### 3.3 Comparação dos motores (critérios da missão)

| Critério | Valhalla | OSRM | GraphHopper (aberto) | OpenRouteService |
|---|---|---|---|---|
| Licença | MIT | BSD-2 | Apache-2.0 | GPL-3 / API com cota |
| Caminhão (peso, eixo, altura, comprimento) | Nativo, por consulta | Só refazendo o perfil (Lua) e reprocessando | Por modelo customizado | Nativo (API) |
| Rodar sem serviço externo | Sim (testado aqui) | Sim | Sim | API externa com cota diária; auto-hospedar é pesado |
| Pontos de passagem e alternativas | Sim | Sim | Sim | Sim |
| Custo de manter | Baixo (um processo, tiles em disco) | Baixo, mas um build por perfil de veículo | Médio (JVM) | Depende do serviço |
| Veredito | **Recomendado** | Bom para auto; ruim para vários veículos | Alternativa | Só para comparação |

Base de mapa: MapLibre GL JS (BSD) com tiles vetoriais estáticos (Protomaps PMTiles a partir do OSM, um arquivo no Cloud Storage) ou o OpenFreeMap (gratuito, sem chave). Busca de endereço: Nominatim público só para cadastro em lote, com no máximo 1 consulta por segundo e identificação genérica; para busca interativa, índice próprio dos municípios do IBGE e das unidades cadastradas. Satélite: só com fonte de licença compatível, como o Sentinel-2 cloudless da EOX (CC BY 4.0 para 2016; versões mais novas em CC BY-NC-SA, que serve ao uso não comercial do NIVON). Esri e Google ficam fora por causa da licença.

## 4. Camadas: fontes e situação

| Camada | Fonte oficial encontrada | Coordenada | Situação |
|---|---|---|---|
| 4.1 Armazéns | CONAB/SICARM (já coletado) | Sim | BigQuery tem só **7 UFs** (MT 3.048; GO 1.155; MS 964; RO 259; TO 239; PA 182; AM 26). Nacional = ampliar a coleta para as outras UFs |
| 4.2 Usinas de etanol de milho | ANP, painel de produtores (arquivo de capacidade autorizada, com CNPJ, município e UF) | **Não** (só município) | A capacidade em t/d de milho não está na ANP; vem de empresa ou UNEM (sinal_qualitativo). Coordenada: cadastro manual por unidade, com fonte |
| 4.3 Esmagadoras | ABIOVE (capacidade por UF), cadastro MT existente | **Não** | Mesma situação: coordenada por unidade com evidência |
| 4.4 Pedágio | ANTT dados abertos, "Dados das Praças de Pedágio" (CSV/JSON, atualizado em 03/11/2026, CC-BY): 289 praças federais com rodovia, km, município, sentido, situação, lat/lon | Sim | **Sem tarifa** na base: a tarifa segue das páginas da ANTT por concessão (processo de 03/12). **Sem praça estadual**: ARTESP bloqueia coleta (não contornar); MS, MT estadual e PR estadual a levantar |
| 4.5 PRF | ANTT dados abertos, "Informações sobre os postos da PRF" (CSV, atualizado em 28/08/2026): 172 postos com rodovia, km, município, lat/lon | Sim | Cobre **só trecho concedido** (MT 7, PA 2). As demais unidades estão em páginas da PRF por estado, sem coordenada. Só unidade fixa, como pede a missão; nada de operação ou fiscalização móvel |
| 4.6 Terminais | ANTT (ferrovia por terminal, já coletado), ANTAQ (instalações portuárias, página de informações geográficas), MAPA/SIPEAGRO | Parcial | Investigar o arquivo geográfico da ANTAQ (o site de dados com Cloudflare continua fora). Terminais ferroviários: a coordenada não vem na base de movimentação |

Regras: unidade sem coordenada confirmada fica fora do mapa e aparece numa lista "sem localização". Nunca usar o centro do município no lugar da unidade sem marcar a classe. Cada ponto leva `fonte`, `data_referencia`, `data_coleta` e `confiabilidade`.

## 5. Calculadora de piso mínimo ANTT

O motor já existe (`referencias.piso_antt_rs_t`). O `fretes_rotas.yaml` registra como vigente a Portaria SUROC/ANTT nº 22, de 28/09/2026 (Anexo II da Resolução 5.867/2020), em vigor desde 30/09/2026, carga lotação, Tabela A. A imprensa confirma uma atualização em 30/09/2026, depois das de janeiro (Resolução 6.076), março (Portaria SUROC 3) e julho (Resolução 6.084).

Falta para homologar: (a) tabela de casos-teste (distância × eixos × tipo de carga) conferida contra a calculadora oficial (calculadorafrete.antt.gov.br), com o resultado anotado à mão pelo Bruno ou capturado sem contornar proteção; (b) histórico de vigências, para calcular o piso de uma data passada; (c) os tipos de carga além de granel sólido, se forem usados.

## 6. Arquitetura proposta e custo

```
BigQuery (camadas, com fonte/data)  ──►  API do terminal (Cloud Run, privado via IAP)
                                          ├─ /rota     → Valhalla (tiles no Cloud Storage)
                                          ├─ /piso     → referencias.py (canônico)
                                          └─ /pedagio  → praças ANTT no traçado + tarifa vigente
MapLibre (dentro do terminal) ◄── tiles vetoriais estáticos (PMTiles no Cloud Storage)
```

- Nenhum serviço novo pago. Valhalla como processo dentro do serviço do terminal ou como um Cloud Run separado escalando a zero, sem acesso público, só atrás do IAP do terminal.
- Tiles: cerca de 10 GB (Brasil inteiro). Opção mais barata: um recorte do Centro-Oeste, Norte e corredores do Sul/Sudeste. Armazenamento: cerca de US$ 0,20/mês.
- Cloud Run escalando a zero com 4 GiB de memória: sem uso, não paga. Com dezenas de consultas por dia, a estimativa fica abaixo de US$ 5/mês. A partida a frio leva de 10 a 30 s até carregar os tiles. A estimativa precisa ser confirmada na conta de faturamento antes de ativar.
- Atualização do OSM: mensal, por job em lote, com a versão dos tiles registrada (data do extrato).
- Cache: rota por (origem, destino, veículo, versão dos tiles) no BigQuery ou em memória. As 10 rotas da PoC podem ficar pré-calculadas para o boletim, sem custo de servidor.

## 7. Conflitos com decisões anteriores (decisão do Bruno)

1. **"Um terminal privado em Cloud Run, via IAP, nenhum segundo frontend"** (ARQUITETURA). A missão pede "módulo web" integrado ao terminal, e o terminal ainda está PENDENTE (F2/F3/F5). Proposta: o mapa é a **primeira tela do terminal**, não um site à parte. Até lá, só dados e API.
2. **"Nenhum painel antes de G0–G4".** O mapa com dados de mercado conta como painel. Proposta: camadas cadastrais (armazém, pedágio, PRF, terminal) e cálculo de rota e piso não dependem do gate de mercado. Frete histórico por corredor só entra depois de G3/G4.
3. **Escopo de custo de transporte.** A homologação de 16/12 deixou de fora uma "calculadora operacional de custo". O piso ANTT é regulatório e pode entrar. Custo estimado de diesel, manutenção e similares fica fora, ou entra claramente marcado como `estimado` e só com aprovação.

## 8. Matriz de riscos

| Risco | Impacto | Mitigação |
|---|---|---|
| Rota do motor ≠ rota real | Distância e pedágio errados | Pontos de passagem por corredor + conferência com o Qualp e com o motorista; classe ESTIMADO sempre |
| Base de pedágio sem estadual | Pedágio subestimado em SP/MS/PR | Exibir "praças estaduais não levantadas"; nunca somar zero |
| Tarifa mudou e não foi atualizada | Valor errado | Vigência por tarifa; alerta de idade; reconferir pela página da ANTT |
| Coordenada errada de unidade | Rota para lugar errado | Validação por UF e município (como no SICARM); unidade sem coordenada fica fora do mapa |
| Partida a frio do roteador | Espera de 10 a 30 s | Rotas do boletim pré-calculadas; instância mínima só se o uso justificar o custo |
| Licença (OSM ODbL, EOX NC) | Uso indevido | Atribuição visível; uso não comercial |
| Exposição pública | Custo e abuso | Só atrás do IAP; sem endpoint público |

## 9. Plano de implementação (para aprovação)

Protótipo navegável (só para aprovação, fora do terminal e sem produção): artifact privado com os corredores, as praças ANTT, os postos fixos PRF, os 450 maiores armazéns PJ de MT e o piso ANTT.


| Fase | Entrega | Depende de |
|---|---|---|
| 2 — Base geográfica | Tabelas no BigQuery: `geo_unidades` (armazém, usina, esmagadora, terminal, PRF, praça) com fonte, data e confiabilidade; SICARM nacional; praças e postos da ANTT; cadastro manual de usinas e esmagadoras com coordenada e evidência | Aprovação |
| 4a — Rota calibrada | 10 corredores com pontos de passagem, distância e praças, comparados com o Qualp; revisão do pedágio Sapezal → Porto Velho | Fase 2 |
| 5 — Piso homologado | Casos-teste contra a calculadora ANTT; histórico de vigências | — |
| 3/6 — Tela | MapLibre dentro do terminal (IAP) | Terminal F2/F3/F5 |
| 7 — Homologação | Conferência independente, documentação e publicação só no terminal | Todas |

## 9a. Modelo de dados geográficos (status Proposto)

Regra: não criar segundo cadastro. As unidades já existentes continuam na fonte canônica (`nivon_observacoes` para SICARM, `nivon_silver.cadastro_agroindustrial_evidencias` para usinas e esmagadoras, CSVs da ANTT para praças e postos). O mapa lê uma **view** que junta essas fontes, mais uma tabela pequena só com o que não existe em lugar nenhum: a coordenada conferida e a correção de localização.

**Tabela nova `nivon_silver.geo_localizacao`** (só acrescenta linhas; a vigente é a última por `unidade_ref`):

| Campo | Tipo | Regra |
|---|---|---|
| `unidade_ref` | STRING | chave da fonte canônica: `sicarm:<CDA>`, `cadastro:<unidade_id>`, `antt_praca:<rodovia>_<km>`, `antt_prf:<rodovia>_<km>` |
| `lat`, `lon` | FLOAT64 | NULL quando não há coordenada conferida; nunca centroide inventado |
| `origem_coord` | STRING | `FONTE` (veio da fonte oficial), `GEOCODIFICADO` (endereço → coordenada, ESTIMADO), `CENTROIDE_MUNICIPIO` (só para desenho, marcado no mapa), `CONFERIDO_MANUAL` |
| `cod_ibge_municipio` | STRING | IBGE 7 dígitos |
| `checagem_municipio` | STRING | `DENTRO`, `FORA`, `SEM_COORD`: ponto dentro do polígono do município declarado (malha IBGE) |
| `correcao` | STRING | JSON `{campo, de, para, motivo}`; o valor original fica preservado |
| `data_coleta`, `carregado_em` | DATE, TIMESTAMP | point-in-time |

**View `nivon_silver.geo_unidades_vigente`** (uma linha por unidade, o que o mapa mostra):

| Campo | De onde vem |
|---|---|
| `unidade_ref`, `categoria` (armazem, usina_etanol_milho, esmagadora, terminal, praca_pedagio, posto_prf), `subcategoria` | fonte canônica |
| `nome`, `nome_padronizado`, `empresa`, `cnpj` (só PJ; pessoa física não entra) | fonte canônica |
| `municipio`, `uf`, `cod_ibge_municipio`, `lat`, `lon`, `origem_coord`, `checagem_municipio` | `geo_localizacao` |
| `atributos` (JSON: capacidade estática, tipo de armazenagem, capacidade de processamento, rodovia/km...) com unidade de medida explícita | fonte canônica, sem converter t/ano em t/dia |
| `natureza` (OFICIAL, INFORMADO, ESTIMADO, PROJETADO), `situacao`, `fonte_nome`, `fonte_url`, `data_referencia`, `data_coleta` | fonte canônica |
| `confiabilidade` (A: fonte oficial com coordenada da fonte; B: oficial geocodificado e DENTRO do município; C: centroide ou FORA; D: sem coordenada, não desenha) | calculado na view |

Regras de qualidade (viram teste antes da Fase 2 terminar):
- duplicidade: mesma categoria + CNPJ/CDA, ou mesmo nome padronizado a menos de 500 m → uma unidade, a outra vira `correcao`;
- coordenada `FORA` do município não desenha como confiável (classe C) e entra na lista de pendências;
- capacidade ausente aparece "sem dado", nunca zero;
- `data_referencia` a partir de 2010, como no resto do NIVON.

Rotas e pedágio ficam fora desta view: o traçado é calculado na hora (Valhalla) e só os 10 corredores do boletim viram linha em `nivon_silver.fretes_rotas` (já existe, com `distancia_km` e pedágio por eixo); na Fase 4a ela ganharia motor, versão do OSM e lista de praças, sem criar outra tabela.

## 10. Critérios de homologação

- Os 10 corredores com distância a no máximo 3% do Qualp ou do trajeto real conhecido, e praças iguais às da lista conferida.
- O piso ANTT igual à calculadora oficial em todos os casos-teste (diferença só de arredondamento).
- Nenhuma unidade sem fonte e data; nenhuma unidade com coordenada fora do município declarado.
- Pedágio: praça sem tarifa aparece como "sem tarifa", nunca como zero.
- Serviço sem acesso público; teste de segurança do IAP; custo medido em 30 dias abaixo do aprovado.
- Full Project Final Gate em PASS antes de qualquer publicação.

## Fontes consultadas

- ANTT dados abertos, [Dados das Praças de Pedágio](https://dados.antt.gov.br/en/dataset/praca-de-pedagio/resource/de9b0e18-7caa-4849-9f64-451302b4c274) e [Informações sobre os postos da PRF](https://dados.antt.gov.br/en/dataset/prf/resource/05cca872-b868-4f66-919c-8b387b042481)
- ANP, [dados abertos de produção de biocombustíveis](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos) e [capacidade de etanol](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-painel-de-produtores-de-derivados-producao-de-biocombustiveis/etanol-capacidade.pdf)
- ANTAQ, [informações geográficas](https://www.gov.br/antaq/pt-br/central-de-conteudos/informacoes-geograficas)
- Piso ANTT 2026: [TranspNet sobre a Resolução 6.076](https://www.transp.net/blog/posts/tabela-frete-antt-2026-resolucao-6076/), [SETCESP](https://setcesp.org.br/?p=204644762), [Portal do Trânsito (vigência de 30/09/2026)](https://www.portaldotransito.com.br/noticias/mobilidade-e-tecnologia/transporte-de-carga/piso-minimo-do-frete-mudou-veja-como-conferir-o-valor-da-viagem/)
- PRF, [unidades por estado](https://www.gov.br/prf/pt-br/canais-de-atendimento/unidades-prf/goias)
