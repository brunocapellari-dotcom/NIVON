# Inteligência hidroviária — validação, implementação e homologação

Data: 18/12/2026. Autor: Claude (thread do canal NIVON), a pedido do Bruno. Base: pacote
`NIVON_Hidrovia_Prova_Dados_2026-12-17` (prova de conceito feita pelo ChatGPT em 17/12/2026).

**Estado: implementado e testado com dados reais de 2025; NÃO homologado em produção.** A homologação
exige a rodada 2010–2025 no Cloud Shell (seção 7) e a coleta do ONS rodando no job `nivon-coletor`.
Nada aqui deve ser lido como "módulo operacional".

Escopo: Miritituba ↔ Santarém, Miritituba ↔ Barcarena, Porto Velho ↔ Itacoatiara e Porto Velho ↔
Barcarena. Cada origem, destino e sentido é tratado separado (8 sentidos). Miritituba é distrito de
Itaituba; na ANTAQ seus terminais aparecem no município de Itaituba.

## 1. O que foi validado no pacote

Reproduzido do zero com código próprio, sobre os mesmos arquivos da réplica (SHA-256 iguais aos do
pacote: Atracacao `f6da33e4…`, TemposAtracacao `bd1f45c8…`, Carga `5d3737ab…`; 116.222 / 116.222 /
2.464.613 registros).

| Afirmação do pacote | Resultado | Observação |
|---|---|---|
| 19.720 atracações no recorte das 8 rotas e 4 grupos | **Confirmado** (19.720) | 916 sem inscrição válida (IMO 9999993 = marcador inválido) |
| 2.856 vínculos candidatos + 2 inconsistentes | **Confirmado com diferença pequena**: 2.858 + 2 | os 2.858 do pacote estão contidos nos nossos; +2 pares de soja em Porto Velho → Itacoatiara |
| Itaituba → Barcarena 2.086, Santarém 163, PVH → Itacoatiara 607 | 2.086 / 163 / 609 | Porto Velho → Barcarena sem pares (1 embarque de soja em 2025) |
| P50 Itaituba → Barcarena milho 249,3 h, soja 218,6 h | **Confirmado** (n=1.099 e 987) | intervalo saída → chegada, não navegação pura |
| P50 PVH → Itacoatiara soja 108,8 h | 109,1 h (n=371) | efeito dos 2 pares a mais |
| "fuso não comprovado; comparar horários brutos" | **Corrigido** | as datas da ANTAQ são hora local do terminal: Pará UTC-3, RO/AM UTC-4. Convertemos tudo para UTC; afeta só PVH → Barcarena (+1 h) |
| Percentis de vazão do ONS do ano inteiro | **Corrigido** | percentil com o ano inteiro olha o futuro; o módulo usa tercis só de antes do corte |
| Série ANA indisponível (HTTP 401) | **Superado** | a cota diária da ANA já está no BigQuery (`ana_telemetria`), 2010+ |
| Line-up AGEO Novo Remanso | **Não usado** | direito de reutilização desconhecido = bloqueado (regra do repo); snapshot do pacote não foi para o repo |
| ABI Porto Velho | **Não usado** | terminal de combustíveis, não grãos (o próprio pacote diz) |
| Arquivos com inscrição de barcaça e IDs | **Mantidos fora do repo** | `vinculos.csv`, `comboios.csv` e eventos ficam só no Cloud Shell |

Os scripts do pacote não foram executados; foram lidos como referência e reescritos dentro da
arquitetura do NIVON.

## 2. O que foi implementado

| Peça | Onde | Natureza |
|---|---|---|
| Coletor novo `ons_hidrologia` (vazão defluente, afluente e natural; nível montante/jusante) de Santo Antônio, Jirau, São Manoel, Teles Pires e Tucuruí, desde 2010 | `src/nivon/fontes/ons_hidrologia.py`, registrado em `executar_fonte`, `registro_fontes`, `config/fontes.yaml` (fonte `ons`), `rodada_cloud_shell.sh` e `conferir.sh` | vazões INFORMADO, níveis OBSERVADO |
| Rotas, fusos, terminais (37 CDTUP), réguas ANA e usinas por rota | `src/nivon/hidrovia/rotas.py` | catálogo |
| Leitura dos eventos ANTAQ (inscrição com 10 dígitos, hora local → UTC, SH4/NCM → grupo, lado embarque/desembarque) | `hidrovia/eventos.py` | INFORMADO |
| Vínculo embarque → desembarque da mesma barcaça (7 regras, ambíguos descartados, nunca escolhidos) | `hidrovia/vinculos.py` | INFERIDO, `CANDIDATO_NAO_CONFIRMADO` |
| Comboios: barcaças que chegam juntas ao mesmo terminal; formação na origem x navegação | `hidrovia/comboios.py` | INFERIDO |
| Fase do rio pela régua da ANA (percentil do dia contra anos anteriores, ±15 dias, mínimo 5 anos) | `hidrovia/hidrologia.py` | ESTIMADO |
| Estimativas: chegada (P10/P50/P90), line-up reconstruído, ciclos pós-descarga, disponibilidade de barcaças, pressão semanal por terminal, backtest | `hidrovia/estimativas.py` | ESTIMADO |
| Relatório e resumo curto (só agregados) | `hidrovia/relatorio.py`, `hidrovia/relatorio_curto.py` | — |
| Extrato da réplica ANTAQ 2010–2025 (revisão fixada, SHA-256 no manifesto) | `src/nivon/experimental/hidrovia_extrato_replica.py` | fonte SECUNDÁRIA, não canônica |
| Rodada de homologação de leitura no Cloud Shell | `scripts/hidrovia_homologacao.sh` | só leitura |

Testes novos (dados inventados, offline): `tests/test_hidrovia.py`, `tests/test_hidrovia_extrato_replica.py`,
`tests/test_fonte_ons_hidrologia.py` — 74 testes. Suíte inteira em 18/12 (após as doze revisões do Codex e a série semanal): 1.415 passaram,
0 falhas (com as dependências do workflow de testes instaladas).

Correções das revisões do Codex na PR 364 (cada uma com teste que falha sem ela):
- comboio e prática de declaração contam barcaças e atracações distintas, não parcelas de SH4. Reprocessado o
  extrato de 2025 do pacote: as práticas por terminal e os 111 comboios (41 + 57 + 13) não mudaram, porque nesses
  terminais cada atracação traz um SH4;
- toda contagem de barcaça e toda carga por barcaça passam por `eventos.por_atracacao` (parcelas de SH4 da mesma
  atracação viram uma, com peso somado): volume por lado, carga por barcaça (fase do rio e chuva), espera,
  operação, ciclo, disponibilidade, pressão e line-up. No extrato de 2025 das 4 rotas nenhuma atracação tem mais
  de um SH4, então o resumo de 2025 saiu idêntico; a proteção vale para os anos de 2010 a 2024;
- `por_atracacao` mantém a rota na chave (parcelas da mesma atracação para destinos diferentes ficam em
  rotas separadas); só a presença física no terminal (espera, pressão, operação) junta as rotas;
- estatísticas de viagem (base de previsão, backtest, viagens por rota, ano e fase, barcaças a caminho) usam
  `vinculos.por_viagem`: uma observação por par de atracações e grupo, e uma por par no recuo TODOS. Em 2025
  os 2.860 vínculos são 2.860 viagens distintas, e o resumo saiu idêntico;
- o ciclo pós-descarga compara cada rota da descarga com a próxima atracação física distinta da barcaça,
  nunca com outra parcela da mesma descarga, então a classificação (volta vazia, volta com carga, outro) não
  depende da ordem das linhas. Em 2025 o resumo saiu idêntico;
- a taxa de volta vazia da disponibilidade conta o retorno por descarga e rota, então a volta de uma rota
  não vira sucesso de outra rota da mesma descarga;
- a disponibilidade não prevê a volta de descarga cujo ciclo já se encerrou antes do retrato (campos
  `ja_voltaram` e `ja_seguiram_outro_ciclo`); barcaça que descarrega e embarca na mesma atracação conta
  como volta carregada com 0 h e também sai da previsão. A volta carregada só encerra o ciclo quando o
  carregamento começa (campo `desfecho_conhecido_em`): chegar ao terminal ainda não diz se a barcaça vai
  carregar, então o retrato não usa esse desfecho antes da hora. Em 2025 só mudaram duas contagens de
  `ja_seguiram_outro_ciclo` em Miritituba -> Santarém; previsões e erro não mudaram;
- a próxima atracação na origem com desembarque declarado (ex.: fertilizante subindo para Itaituba) conta como
  volta carregada, nunca como volta vazia, mesmo sem o embarque no destino registrado; o desfecho fica
  conhecido na chegada. Em 2025 nenhuma volta vazia mudou (3.160, 389, 2.706 e 30); casos antes "outro"
  passaram a volta carregada (ex.: Miritituba -> Barcarena com fertilizante de 9 para 56), e as horas
  dessa volta ficam largas (P90 acima de 1.400 h) porque a barcaça pode ter feito viagens fora do escopo no
  meio. Disponibilidade, previsões e erro não mudaram;
- a cobertura do ano no manifesto aceita também a data ISO que o extrator grava quando o Parquet traz
  timestamp, então o ano corrente não some do resumo curto;
- `por_atracacao` junta pela rota municipal: parcelas de dois terminais do mesmo município na mesma
  atracação são uma barcaça (contagens, carga por barcaça, ciclos e disponibilidade); o volume em toneladas
  não muda. Em 2025 só os retratos de disponibilidade mudaram;
- a extração apaga manifesto e extratos da rodada anterior antes de tocar a fonte: se a rodada nova falhar
  cedo, `--listar-validados` sai com erro e a homologação para em vez de analisar dado antigo;
- linha do ONS truncada ou com colunas a mais falha fechado;
- `vinculos.csv` e `comboios.csv` trazem status e natureza, e o backtest sai como ESTIMADO;
- a rodada de homologação analisa só os anos que a própria rodada validou (situação OK no manifesto); extrato
  de rodada anterior ou de ano que falhou é apagado e não entra.

### Premissas do pedido e como cada uma foi tratada

| Premissa | Tratamento |
|---|---|
| Fontes gratuitas | ANTAQ (réplica CC-BY-4.0), ANA, ONS, clima já coletado. Nada pago. |
| Separar origem, destino e sentido | 8 sentidos; descida (carregada) e subida (vazia/fertilizante) nunca somados. |
| Nível, vazão, correnteza, calado, chuva, restrições | Nível: régua ANA por rota. Vazão: ONS. Chuva: `clima.acum_7d` (Miritituba e Santarém). Calado: **sinal indireto** pela carga por barcaça por fase do rio. Correnteza e restrições de navegação (avisos da Marinha): **sem série gratuita estruturada** — lacuna. |
| Carregadas, vazias, fertilizantes | Embarque = sai carregada (declarado); desembarque = sai descarregada. No ciclo seguinte da mesma barcaça: RETORNO_VAZIO (próximo embarque na origem sem carga no meio, INFERIDO) x RETORNO_COM_CARGA (embarque no destino ou desembarque declarado na origem, ex.: fertilizante capítulo 31 subindo). |
| Separar navegação, carga, descarga, espera, formação | Espera (chegada → atracação), operação (atracação → desatracação), formação do comboio, navegação (limite superior) e retorno, cada um em seção própria. |
| Barcaças-pulmão | Não há campo que a identifique. Espera chegada → atracação acima de 120 h no destino é contada como fração de "espera longa" (INFERIDO) por terminal; na origem, a pulmão entra na formação do comboio. Nunca é somada à navegação. |
| Atracação ≠ viagem confirmada | Todo vínculo é `CANDIDATO_NAO_CONFIRMADO` / INFERIDO. |
| Estimativa ≠ observado | Cada número leva natureza; nenhum cálculo sai como OBSERVADO. |
| Reaproveitar o NIVON | ANA, clima e BigQuery existentes; coletor ONS no mesmo contrato e no mesmo job. |

## 3. Evidência com dados reais (2025, só agregados)

Rodada local sobre a réplica 2025, cota ANA do BigQuery e ONS 2015/2020/2025/2026; corte do backtest
em 01/07/2025 (treino 1.182 vínculos, teste 1.614).

**Viagem da barcaça, saída → chegada (h, P10 | P50 | P90):** Itaituba → Barcarena milho 174,7 | 249,3 |
316,4 (n=1.099), soja 146,9 | 218,6 | 307,0 (n=987); Itaituba → Santarém milho 42,2 | 87,1 | 290,2 (n=120),
soja 36,5 | 70,6 | 204,2 (n=43); Porto Velho → Itacoatiara soja 77,9 | 109,1 | 167,9 (n=371), milho
109,5 | 213,2 | 395,3 (n=232).

**Comboios (INFERIDO):** Itaituba → Barcarena, destino BRPA018: 41 comboios, navegação P50 121,5 h,
formação P50 68,0 h. Porto Velho → Itacoatiara: BRAM014 57 comboios, navegação P50 99,6 h, formação
23,4 h; BRAM091 13 comboios (amostra pequena). A navegação do comboio (≈100–120 h) fica perto dos
tempos publicados (TCU 60–92 h na descida do Madeira; 5–6 dias Miritituba → Barcarena); a diferença
para o intervalo por barcaça (≈220–250 h) é formação, espera e pulmão.

**Calado (sinal indireto):** Porto Velho → Itacoatiara, carga por barcaça na descida: rio BAIXO P50
1.223,5 t (n=42) x NORMAL 1.842 t x ALTO 1.906 t. Nas rotas do Tapajós a régua de Itaituba tem
falhas e a diferença por fase é pequena.

**Backtest de chegada (erro absoluto mediano h / cobertura P10–P90):**

| Rota e grupo | Sem rio | Fase da cota ANA | Vazão ONS |
|---|---|---|---|
| Itaituba → Barcarena milho (n=1.092) | 57,2 / 0,89 | 59,8 / 0,89 | 59,8 / 0,86 |
| Itaituba → Barcarena soja (n=72) | 58,0 / 0,69 | 36,8 / 0,72 | 38,1 / 0,54 |
| Itaituba → Santarém milho (n=114) | 38,1 / 0,71 | 38,1 / 0,71 | 41,9 / 0,65 |
| Porto Velho → Itacoatiara soja (n=89) | 37,3 / 0,58 | 39,1 / 0,49 | 38,0 / 0,58 |
| Porto Velho → Itacoatiara milho (n=232) | 111,4 / 0,29 | 110,4 / 0,32 | 110,7 / 0,29 |

Conclusão honesta: o rio **não melhora de forma consistente** a estimativa de chegada; só ajuda em
Itaituba → Barcarena soja. O milho do Madeira é mal estimado (cobertura 0,29): a variação vem da
operação (espera, pulmão), não do rio. Estimativas de chegada são indicativas, não ETA.

**Disponibilidade de barcaças vazias voltando em 14 dias (esperadas x vistas depois):**
Itacoatiara → Porto Velho 81/80, 75/75, 34/41, 7/32, 45/44 (erro agregado ≈ 12,5%); Barcarena →
Miritituba 72/58, 70/88, 84/91, 48/79, 60/60 (≈ 18,6%). Rotas pequenas (Santarém) ficam ruidosas.
Desde a sétima e a oitava revisões do Codex a descarga cujo ciclo já se encerrou antes do retrato (voltou
vazia, voltou carregada ou foi a outro lugar) sai da previsão (antes ela entrava de novo); com isso o erro
somado das duas rotas foi de 106 para 104 barcaças em 648 vistas (≈ 16%). A taxa de volta continua sendo a fração simples das descargas de 30 a 120 dias antes, o que
tende a subestimar a volta das que ainda não voltaram (as rápidas já saíram da conta): limitação conhecida.

**Pressão:** 44 de 345 semanas-terminal sinalizadas (fila e tempo acima do histórico do terminal).

Chuva: a série `clima.acum_7d` está completa de 01/01/2010 a 30/06/2025 para Miritituba e Santarém
(5.660 dias cada, sem negativos). Tercis antes do corte: Miritituba 19,7 / 57,9 mm; Santarém 25,1 /
76,2 mm. O cruzamento chuva x navegação sai na rodada do Cloud Shell (ainda sem resultado real).

## 4. Maturidade por objetivo

| Objetivo | Situação |
|---|---|
| Identificar empurradores | **Não estimável com fonte gratuita.** A ANTAQ registra a barcaça; o empurrador não aparece. AIS do Amazonas é parcial e o marítimo/AIS foi desligado em 16/12. |
| Barcaças e composição dos comboios | Barcaças: sim (inscrição). Comboio: INFERIDO por chegada conjunta; composição = barcaças vinculadas, não o comboio declarado. |
| Movimentações e viagens | Reconstrução retrospectiva (INFERIDO), com a defasagem de publicação da ANTAQ. |
| Chegadas, atracações, carga e descarga | Histórico: sim, por terminal. Futuro: P10/P50/P90 com backtest; qualidade varia por rota (tabela acima). |
| Line-up por terminal | Line-up **reconstruído** (realizado), nunca programado. Line-up programado público (AGEO) tem direito de uso desconhecido = bloqueado. |
| Disponibilidade futura de barcaças | ESTIMADO, calibrado (≈16% de erro somado nas duas rotas grandes). Empurradores: não estimável. |
| Gargalos e pressões | Índice semanal por terminal; validação externa pendente. |

## 5. Fontes e direitos

| Fonte | Uso | Direito | Situação |
|---|---|---|---|
| ANTAQ SDP oficial | eventos | aberto oficial | download bloqueado por Cloudflare desde 08/12 (DECISOES) |
| Réplica Hugging Face `vinicius-souza/antaq`, revisão `ff0349fa…` | eventos 2010 até o ano atual (o que a revisão tiver) | CC-BY-4.0 declarada por terceiro | secundária, não canônica; não grava no BigQuery |
| ANA (telemetria/HidroWeb) | cota diária das réguas 17730000, 17900000, 15400000, 16030000 | aberto oficial | já coletada |
| ONS dados abertos (CSV anual) | vazão e nível das usinas | CC-BY 4.0 (portal do ONS) | coletor novo, aguarda implantação |
| Clima NIVON (`clima.acum_7d`) | chuva no Tapajós | dado derivado próprio | já coletado; sem polo no Madeira |
| AGEO Novo Remanso (line-up) | — | desconhecido | bloqueado |
| AIS | empurradores | — | sem fonte gratuita com cobertura; desligado |
| Avisos aos navegantes / restrições | restrições | oficial (Marinha) | sem série estruturada; candidata: portarias da Capitania Fluvial de Porto Velho sobre calado no Madeira (PDF); lacuna |

## 6. Limitações registradas

1. Vínculos e comboios são inferências; não há contrato de viagem nem AIS para confirmar.
2. O ano da ANTAQ traz chegadas do ano anterior; bordas de ano têm vínculos a menos.
3. Barcarena não tem régua da ANA (estuário com maré); o trecho baixo usa Santarém.
4. A usina de São Manoel mede só parte da água do Tapajós (sem Juruena/Jamanxim): proxy parcial.
5. Vazão não é correnteza; correnteza e calado oficial não têm série gratuita.
6. O "limites trocados" do boletim de 11/12 (Itaituba e Porto Velho) não se reproduziu nos dados
   atuais da ANA no BigQuery.
7. Chegadas do Madeira (milho) têm cobertura baixa no backtest; usar só como ordem de grandeza.

## 7. Homologação — passos do Bruno

1. Revisar e mesclar a PR (Codex revisa antes).
2. Implantar como de costume: `bash scripts/atualizar_hoje.sh` no Cloud Shell. O coletor `ons_hidrologia`
   entra no job (fonte `ons`, intervalo 24 h).
3. Carregar o histórico do ONS 2010+ (etapa 5 de `scripts/rodada_cloud_shell.sh`, já incluída).
4. Rodar a homologação de leitura: `bash scripts/hidrovia_homologacao.sh` (2010 até o ano atual, corte 2024-01-01)
   e colar o resumo final na conversa. Rodar de novo toda semana atualiza a estimativa semanal (8.2) e
   confere a anterior.

Critérios para declarar o módulo homologado:

- `nivon_core.saude_fontes` com `ons_hidrologia` OK por 5 dias seguidos e `conferir.sh` com "Vazão ONS
  das hidrovias (2010+)" acima do mínimo.
- Rodada com ≥ 14 dos 16 anos de 2010–2025 extraídos e 2025 com o mesmo SHA-256 da prova de conceito
  (2026 entra se a revisão fixada da réplica tiver o ano; parcial, não conta no critério).
- Backtest com corte em 2024-01-01: cobertura P10–P90 ≥ 0,6 em Itaituba → Barcarena (milho e soja) e
  Porto Velho → Itacoatiara soja; disponibilidade com erro agregado ≤ 25% nas duas rotas grandes.
- Rotas que não atingirem o critério ficam marcadas "indicativo" no produto.

Próximo degrau, depois da homologação: gravar os agregados (não os vínculos) numa tabela própria do
BigQuery e levar ao boletim — decisão do Bruno.

## 8. Anos cobertos e acompanhamento semana a semana (18/12)

Pergunta do Bruno: "só de 2025? não puxa o histórico de antes e nem de 2026?" e "precisamos ver um
jeito de ter essa movimentação semana a semana".

**Anos.** O módulo foi feito para 2010 em diante; a evidência da seção 3 usa só 2025 porque é o extrato
que veio no pacote e o download da réplica é bloqueado no ambiente do Claude. A homologação no Cloud
Shell baixa de 2010 até o ano atual (`ANOS` padrão = `2010:<ano atual>`). 2026 entra se a revisão fixada
da réplica (`ff0349fa…`, inspecionada em 23/10/2026) tiver os arquivos do ano; se não tiver, o manifesto
diz "ausente na revisão fixada" e os outros anos seguem. O manifesto guarda a primeira e a última data de
cada ano, e o resumo curto mostra até que dia vai o ano mais recente. O download oficial da ANTAQ segue
bloqueado por Cloudflare (não contornado), então a réplica não acompanha o ano em curso.

**Série semanal** (`nivon.hidrovia.relatorio.movimentacao_semanal`, arquivo `semanal.csv`, só agregados):
barcaças e toneladas por semana (segunda a domingo, hora local do terminal), rota, sentido, lado e grupo.
Embarque conta na semana em que a barcaça saiu carregada; desembarque, na semana em que chegou. Grupo
TODOS conta a barcaça uma vez. Natureza INFORMADO (registro declarado à ANTAQ, contado por atracação).
A última semana sai marcada parcial; semana sem linha é semana sem registro, não zero confirmado. O
resumo traz as últimas 8 semanas. Em 2025 (dezembro): Miritituba -> Barcarena 72, 91 e 79 barcaças
saindo carregadas por semana; Porto Velho -> Itacoatiara 76, 63 e 53.

**O que dá para acompanhar toda semana com fonte gratuita**

| Sinal | Fonte | Frequência e atraso | Natureza | Situação |
|---|---|---|---|---|
| Nível do rio nas 4 réguas | ANA telemetria | diário, dado do próprio dia | OBSERVADO | no job, em dia (18/12) |
| Vazão e nível das usinas | ONS CSV anual | diário | INFORMADO (vazão) / OBSERVADO (nível) | entra com a implantação |
| Chuva de 7 dias (Tapajós) | clima NIVON | diário | ESTIMADO | no job |
| Navios na fila (Santarém, Vila do Conde, Itacoatiara) | line-up CDP oficial e agência | diário | INFORMADO (programado ≠ realizado) | no job; só navios |
| Escalas e exportação de graneleiros | IMF PortWatch | semanal, ~1 semana de atraso | ESTIMADO (AIS) | no job; só navios |
| Barcaças por rota e sentido | ANTAQ (réplica) | sem atualização (réplica congelada; oficial bloqueado) | INFORMADO | série semanal histórica, não do ano em curso |
| Empurradores | — | — | — | sem fonte gratuita |

**Lacuna principal:** barcaças da semana corrente. Candidata já ao alcance: o line-up oficial da CDP em
Santarém, que o coletor `portos` já lê todo dia, traz linhas de barcaça que hoje são descartadas
(carga < 10 mil t, `CDP_NAVIO_MIN_T`). Antes de transformar isso em série é preciso ver a página real
(o ambiente do Claude não acessa o cdpport) para saber se cada linha é uma barcaça ou um comboio e como o
status muda. Cobre só a chegada em Santarém, não Barcarena nem Itacoatiara.

### 8.1 Fontes pesquisadas para a semana corrente (18/12)

Perguntas do Bruno: o line-up da CDP tem todas as barcaças? Porto Velho não entra na CDP; e os projetos do
GitHub e os documentos públicos? Resultado da pesquisa (nada abaixo foi incorporado ao código ainda):

| Fonte | Cobre nas 4 rotas | Frequência e atraso | Gratuito / uso | Conclusão |
|---|---|---|---|---|
| Line-up CDP (cdpport, domínio 6) | Só o porto organizado de Santarém (inclui o terminal da Cargill): chegadas de Miritituba -> Santarém. Não cobre ETCs de Miritituba, TUPs de Barcarena/Vila do Conde, Itacoatiara nem Porto Velho | diário, programado (não realizado) | público | candidata só para Santarém; falta ver a página real para saber se cada linha < 10 mil t é barcaça ou comboio |
| SOPH (Porto Velho) | — | sem line-up nem estatística mensal publicada; no site há PDZ, plano de contingência de cheia/seca, relatório ambiental semestral (RMA, sem movimentação) e pagamentos | público | sem fonte de movimentação |
| Portarias da Capitania Fluvial de Porto Velho (publicadas no site da SOPH) | restrições de calado/comboio no Madeira | quando há portaria | público | candidata a registro de restrições (PDF, irregular) |
| TUPs de Itacoatiara, Barcarena e ETCs de Miritituba | — | nenhum line-up público de barcaças encontrado | — | lacuna |
| SGB/SACE boletins de alerta hidrológico (Amazonas e Madeira) | nível e previsão de nível em Porto Velho, Itacoatiara, Óbidos, Santarém | semanal | público, sem termos explícitos | candidata: previsão de nível (PROJETADO) para navegabilidade; falta ver o formato bruto |
| ANTAQ Estatístico Aquaviário | todas as rotas (atracações por barcaça) | publicações anual (2025, saiu em 11/02/2026) e semestral; boletim trimestral mais recente encontrado 3T2025; arquivos do ano corrente no site oficial atrás de Cloudflare | público | já é a base do módulo; ano corrente segue bloqueado |
| Relatório trimestral Hidrovias do Brasil | corredor Norte agregado (Miritituba -> Barcarena), sem rota/semana | trimestral, ~6 semanas após o trimestre (3T26: 1.944 mil t, -14% a/a) | público | referência de conferência trimestral (INFORMADO), não semanal |
| Cargill, Bunge, Amaggi, ADM, Cianport | — | não encontrei volume por rota publicado | — | lacuna |
| GitHub | projetos de análise dos arquivos anuais da ANTAQ (mesma base, sem dado novo); nenhum coletor de barcaças | — | — | nada a reaproveitar |
| AIS aberto (Open Waters aiscast, Global Fishing Watch) | aiscast é beta, sem SLA, cobertura no norte da Europa e agregado AISHub; GFW exige conta e é para uso não comercial; empurradores e barcaças da Amazônia têm AIS irregular | — | conta/termos | sem cobertura confirmada nas rotas |
| MDF-e aquaviário | — | consulta pública só por chave de acesso de cada manifesto, com reCAPTCHA, e mostra resumo mascarado; dados completos só para emitente e autorizados com certificado digital; não há base pública agregada | público só por documento | inviável para série (sem lista de chaves, sem conteúdo) |
| Painel de Movimentação da ANTT (MDF-e + RNTRC) | só rodoviário | — | público | não cobre barcaça (o NIVON já coleta `antt_*`) |
| AIS de empurrador | a NORMAM-511 (equipamentos da navegação interior) não exige AIS para embarcações de navegação interior abaixo do regime SOLAS; transmissão é voluntária e irregular | — | agregadores comerciais (MarineTraffic, VesselFinder) são pagos para dados e não foram usados (termos não conferidos nesta pesquisa); AISHub troca dados por receptor próprio; GFW exige conta | sem fonte gratuita e permitida |
| Despacho e autorização de saída da Capitania | — | sistema da Marinha sem consulta pública | — | lacuna |
| Notas fiscais (NF-e) | — | sigilo fiscal; consulta só por chave | — | inviável |

Conclusão: não há fonte gratuita que dê as barcaças da semana corrente nas 4 rotas. O mais próximo é o
line-up da CDP só para Santarém e, como contexto semanal, a previsão de nível do SGB.

### 8.2 Estimativa semanal das barcaças até a semana corrente (18/12)

Pedido do Bruno: "Montar a estimativa". Como não há fonte gratuita com as barcaças da semana em curso
(8.1), o módulo estima as semanas que faltam entre a última semana completa da ANTAQ e hoje, por rota,
sentido e lado (embarque/desembarque). **Tudo sai com natureza ESTIMADO**; nada disso é observado.

- Código: `src/nivon/hidrovia/nowcast.py` (sem dependência externa). Sinais: `scripts/hidrovia_sinais_semanais.sql`
  (só leitura no `nivon_raw.nivon_observacoes`, agregado por semana). Rodado na etapa 6/6 de
  `scripts/hidrovia_homologacao.sh`.
- Sinais usados (todos já coletados pelo NIVON):
  - escalas e toneladas exportadas de graneleiros no porto de destino da descida (PortWatch: Vila do
    Conde para Barcarena, Santarém, Itacoatiara), semana anterior completa, ESTIMADO (AIS), 2019+;
  - cota média da régua da rota na semana anterior já fechada (ANA, OBSERVADO, 2010+); a semana
    corrente, incompleta, não entra, para o backtest não usar dias que ainda não teriam acontecido;
  - chegada de soja e milho por caminhão no município de origem (MDF-e/ANTT, INFORMADO, mensal,
    2024-07+, com 45 dias de atraso).
- Três métodos, escolhidos por série conforme o erro no backtest:
  - **persistência**: média das 4 últimas semanas que a ANTAQ já publicou;
  - **sazonal**: persistência + quanto a mesma época dos anos anteriores muda entre a janela e a semana;
  - **modelo**: persistência + regressão com encolhimento (ridge) do desvio sobre a mudança sazonal e
    sobre quanto cada sinal mudou. Um sinal só entra se cobre ≥ 80% das 104 semanas de treino mais
    recentes (PortWatch 2019+ e MDF-e 2024+ não derrubam o treino desde 2010).
- Backtest de origem móvel: para cada semana desde o corte, estima como se a ANTAQ tivesse publicado só
  até 4, 13, 26 ou 52 semanas antes e compara com o registrado. Erro = WAPE (soma dos erros / soma do
  registrado); faixa P10–P90 tirada dos resíduos. O método da semana corrente é o de menor erro na
  defasagem mais próxima (empate vai para o mais simples).
- Semana sem registro dentro do período coberto conta como zero registrado só para calibrar (é
  ausência de registro, não zero confirmado de movimento).
- Troca pelo observado: rodar de novo depois que a ANTAQ publicar guarda a estimativa anterior
  (`nowcast_anterior.csv`) e a compara com o registrado (`nowcast_conferencia.csv`, erro e se caiu na
  faixa). A estimativa nunca substitui a série; ela fica ao lado, rotulada.

**Evidência local (só 2025, único ano disponível no ambiente do Claude).** Backtest desde 07/07/2025,
275 semanas-série, WAPE modelo | persistência | sazonal:

| Defasagem | Modelo | Persistência | Sazonal | Faixa P10–P90 do modelo |
|---|---|---|---|---|
| 1 semana | 0,260 | 0,252 | 0,252 | 76% |
| 2 semanas | 0,279 | 0,264 | 0,264 | 76% |
| 4 semanas | 0,327 | 0,306 | 0,306 | 74% |
| 8 semanas | 0,415 | 0,362 | 0,362 | 58% |

Com um só ano de treino os sinais **não** ganham da persistência e o sazonal não tem anos anteriores
(fica igual à persistência), então a seleção escolhe persistência e marca AMOSTRA_PEQUENA. A
calibração de verdade, com 2010–2025 e PortWatch 2019+, só sai na rodada do Cloud Shell. Correlações
de 2025 que justificam testar os sinais: Miritituba → Barcarena desembarque × PortWatch Vila do Conde
0,53; Miritituba → Santarém × PortWatch Santarém 0,49; Porto Velho → Itacoatiara × régua 0,77 (em
grande parte sazonal) e × PortWatch Itacoatiara só 0,06.

**Limitações.** Em dezembro de 2026 a ANTAQ disponível termina em 22/12/2025: a estimativa da semana
corrente fica a ~51 semanas do último dado, onde o erro é o da defasagem de 52 semanas do backtest.
PortWatch é AIS com cobertura parcial e só de navios; MDF-e é mensal, por caminhão e só desde
2024-07; a régua de Itaituba tem falhas. Empurradores não entram.

**Critério para usar a estimativa no produto:** na rodada 2010–2025 com corte em 2024-01-01, o método
escolhido precisa ter WAPE ≤ 0,35 em 13 semanas e faixa P10–P90 entre 60% e 90% nas rotas grandes
(Miritituba → Barcarena e Porto Velho → Itacoatiara, embarque); série que não atingir fica
"indicativa".

