# Boletim Diário de Inteligência de Mercado e Logística (Agro)

Especificação do produto definida pelo Bruno em 03/12/2026. Esta especificação passa a orientar o que o NIVON coleta.
O catálogo legível por máquina é o arquivo único `config/fontes.yaml` (fontes, direitos, grade do boletim e `modo_distribuicao`), lido por `src/nivon/nucleo/config.py` e verificado por `tests/test_fontes_catalogo.py`.

## Produto

- Uso: **próprio** (decisão do Bruno, 03/12/2026). O boletim não é vendido nem redistribuído a terceiros. O formato segue o de um boletim para tradings e transportadoras.
- Envio diário às **07h30 (Brasília)**. Toda coleta precisa estar concluída até 06h30, deixando uma hora de folga.
- Regra visual: variação % positiva em verde e negativa em vermelho.
- Contingência: se uma fonte falhar, mostrar o último dado válido com `(Atualizado em DD/MM)`. Ausência de dado nunca vira zero.

## Grade semanal

| Dia | Módulos |
|---|---|
| Todos | Resumo de Mercado + Hidrologia (fixos) |
| Segunda | Meteorologia (INMET/CPTEC/Agritempo) + Rodovias BR-163/BR-364 (DNIT/PRF) |
| Terça | Line-up dos portos Santos, Paranaguá, Barcarena, Itaqui, Santarém e Rio Grande (por produto, com tempo de espera); ritmo de exportação Secex; diesel ANP S-10/S-500 (MT, PA, RO, MS, GO, MG, SP, PR); fretes de 9 rotas prioritárias (Sorriso→Rondonópolis, Santos, Paranaguá, Uberaba, Dom Aquino, Itiquira, Alto Araguaia; Sinop→Miritituba; Sapezal→Porto Velho) (frete de mercado, variação semanal, piso ANTT R$/t, pedágio) |
| Quarta | Colheita/plantio (Conab, IMEA, DERAL) |
| Quinta | Meteorologia |
| Sexta | USDA Crop Progress, Bolsa de Cereales de Buenos Aires, USDA Export Sales |
| Dia 15 (especial) | IMEA comercialização e O&D MT, WASDE, levantamento Conab, Secex mensal + média ANP, ANTT SIADE Rondonópolis→Santos + tarifa-teto, BI TRC/MDF-e |

### Calendário de divulgação (grade em produção a partir de 07/12/2026)

Cada relatório sai no dia em que a fonte já publicou o dado novo. Fonte canônica: `config/fontes.yaml` (`boletim.modulos[*].dias`); o especial usa o token `especial_mensal` (dia 15 ou 1º dia útil após o levantamento Conab).

| Relatório | Dia | Por que nesse dia (publicação da fonte) |
|---|---|---|
| Cotações + notícias | seg–sex | CBOT/ICE/B3/Yahoo, CEPEA e IMEA fecham no dia útil anterior |
| Rios (ANA telemetria) | seg–sex | telemetria horária; 7 dias de histórico |
| Clima + ENSO | seg, qui | previsões 7/15 dias; NOAA ONI mensal |
| Fundos (CFTC COT) | seg | CFTC publica na sexta 15h30 ET (posição de terça) |
| Line-up dos portos | ter | agências/autoridades atualizam no início da semana |
| Exportação (Secex + ANEC) e fertilizantes | ter | Secex semanal sai na segunda; ANEC na terça |
| Combustíveis (ANP) | ter | levantamento semanal publicado na sexta/segunda |
| **Fretes** | ter | IMEA (frete atual), tabela mensal do Bruno (histórico) e MDF-e (volume da rota) |
| Plantio e Colheita (Conab progresso, mapas por produto) | qua | Conab publica na segunda/terça |
| Safra EUA/Argentina | sex | Crop Progress (seg), Export Sales (qui), MAGyP (qui) |
| Especial mensal + **Fluxo rodoviário (MDF-e)** | dia 15 | WASDE, Conab, IMEA comercialização, ANTT SIADE e painel MDF-e (mês fechado) |

**Fretes (terça):** uma tabela por origem (Sorriso, Sinop, Sapezal, Querência, Rondonópolis) com frete atual IMEA, mesmo mês do ano anterior e média do mesmo mês nos anos anteriores (tabela "MT Históricos" informada pelo Bruno, PDF privado em `gs://nivon-data-raw-2026/entrada/fretes/`, nunca no GitHub) e volume MDF-e da rota no último mês. Códigos da tabela: TRO = Rondonópolis, STOS = Santos, TIA = Araguari, TIA / TIUB = corredor agregado Araguari/Uberaba (sem rateio entre as cidades), PVH/MTBA = Porto Velho (Sapezal) ou Miritituba/Itaituba (Sorriso e Sinop), TIPA = Palmeirante. CSV semanal opcional no contrato de `config/fretes_rotas.yaml` (série `frete_mercado`).

**Fluxo rodoviário (dia 15):** painel MDF-e da ANTT, origem só em MT/RO/PA, produtos soja, milho e farelo, destinos Rondonópolis, Dom Aquino, Alto Araguaia, Itiquira, Itaituba (Miritituba), Santarém, Porto Velho, Rio Verde, São Simão (GO), Araguari, Uberaba, Santos/Guarujá, Paranaguá, São Francisco do Sul, Barcarena e Palmeirante.

**Resumo de Mercado (diário):** CBOT soja/milho/trigo (1º e 2º contratos), ICE café/algodão/açúcar, CEPEA soja Paranaguá/milho/açúcar, IMEA soja/milho Sorriso e algodão, prêmio da soja em Paranaguá, paridade MT (IMEA), dólar comercial (17h) + PTAX, etanol B3, Brent, Selic/DI futuro e 8 notícias via RSS (Notícias Agrícolas, Canal Rural, Agrolink, MAPA).

**Hidrologia (diária):** estações ANA 16030000 Itacoatiara, 15400000 Porto Velho, 17730000 Itaituba e 17900000 Santarém.

**Rotas de frete:** Sorriso→Rondonópolis, Sorriso→Santos, Sorriso→Paranaguá, Sorriso→Uberaba, Sinop→Miritituba e Sapezal→Porto Velho.

## Situação em 03/12/2026 (28 itens)

- **Já no coletor de produção:** PTAX, Conab, ANTT ferrovia e marítimo. O marítimo cobre hoje só Imbituba, que não está no boletim.
- **Há código, mas fora do coletor:** CEPEA, Secex/ComexStat, diesel ANP, ANA (falta configurar as 4 estações), INMET, CPTEC e MDF-e. O IMEA só tem validação, sem coleta.
- **Sem código:** CBOT, ICE, etanol B3, DI futuro, Brent, notícias RSS, prêmio, paridade, line-up dos 6 portos, DNIT/PRF, Agritempo, fretes de mercado, piso ANTT/pedágio, DERAL, USDA (Crop Progress, Export Sales, WASDE) e Bolsa de Cereales.

### Código que já existe fora da `main` do NIVON (levantado em 03/12/2026)

Antes de escrever qualquer coletor, reaproveitar estes. Nenhum roda em produção hoje.

| Item do boletim | Onde já existe | Status lá |
|---|---|---|
| Line-up Santos, Paranaguá, Vila do Conde (Barcarena), Santarém, Itaqui | AgroLogMT `collector/official_lineup_html.py`, `official_lineup_pdf.py`, `lineup_normalizer.py`, `config/maritime_lineup_sources.v1.json` | gated (Rio Grande ausente) |
| USDA Crop Progress (milho, soja, algodão, trigo) | AgroLogMT `collector/nass_quickstats*.py` | gated |
| WASDE | AgroLogMT `collector/usda_wasde.py` | gated |
| USDA Export Sales, PSD | AgroLogMT registry `usda_fas_export_sales`, `usda_fas_psd` | gated |
| ANA HidroWeb | AgroLogMT `collector/ana_hidrowebservice.py`, `p0_adapters.py` | gated |
| INMET, CPTEC | AgroLogMT `collector/inmet_daily.py`, `cptec_forecast.py` | planned |
| ANP diesel | AgroLogMT registry `anp_diesel`; branches NIVON `anp_resumo_lpc.py` | gated |
| Selic | branches NIVON `bcb_sgs_selic.py` | não integrado à main |
| Notícias | branches NIVON `coleta_web.py`, `historico_noticias.py` | não integrado à main |
| NOAA, FRED (Brent), EIA, NASS (chaves) | branches NIVON `fontes_abertas_lote.py` | só consulta pontual |
| Brent, Bolsa de Cereales, NOAA CPC | AgroLogMT registry | planned, sem código |

Sem código em lugar nenhum: CBOT, ICE, B3 (etanol, DI), prêmio, paridade, DNIT/PRF, piso ANTT/pedágio, Rio Grande.

## Direitos de uso

Decisão de 03/12/2026: `modo_distribuicao` em `config/fontes.yaml`. No modo `interno` (padrão) tudo é exibido. No `externo`, o montador oculta toda série com `direito_uso = uso_interno_ia` (CEPEA, prêmio Paranaguá, CBOT/ICE/Brent via Yahoo, B3, dólar 17h).

### Histórico: análise para uso próprio

Como o boletim é de uso próprio e não é redistribuído, a maior parte dos bloqueios comerciais deixa de se aplicar. Restam estes cuidados:

| Fonte | Situação para uso próprio |
|---|---|
| CEPEA (CC BY-NC 4.0) | Permitido, com citação da fonte. Se o boletim for usado para fechar negócios de uma empresa, confirmar se isso conta como uso comercial. |
| CBOT, ICE, B3 (etanol, DI), dólar de fechamento | Sem licença de redistribuição; usar cotação atrasada de fonte pública que permita uso pessoal e respeitar os termos e limites de acesso do site. Nunca repassar o boletim a terceiros. |
| IMEA, Agritempo, Bolsa de Cereales, prêmio | Consulta para uso próprio; respeitar os termos e não burlar login ou bloqueio. |
| Notícias RSS | Título + link. |
| Fretes de mercado | Informados pelo Bruno (classe INFORMADO, nunca OBSERVADO), com data de referência de cada cotação. |

Se um dia o boletim for compartilhado com terceiros ou vendido, esta tabela precisa ser revista antes do envio.

## Desenho do coletor novo

O coletor atual (`src/nivon/carga/registro_fontes.py`) tem 4 fontes escritas à mão. Na proposta, ele passa a ser guiado pelo catálogo:

1. **Catálogo como fonte da necessidade:** `config/fontes.yaml` diz, para cada fonte, as séries, o direito de uso, a situação (`ativa`, `em_construcao`, `pendente`) e o intervalo; e, para o boletim, os módulos por dia. Fonte `ativa` precisa estar no coletor (teste).
2. **Um adaptador por fonte, com contrato único:** cada adaptador recebe o contexto e devolve linhas com `fonte`, `serie`, `valor`, `unidade`, `data_referencia`, `data_publicacao`, `data_coleta`, `classe` (OBSERVADO etc.) e o hash do bruto. O adaptador reaproveita os módulos que já existem em vez de reescrevê-los.
3. **Tabela única para o boletim:** `nivon_raw.nivon_observacoes`, que já existe no código (`sql/bigquery/002_observacoes_fontes_reais.sql`). A carga é idempotente por dataset_id+identidade+fingerprint, guarda revisões e tem RAW por SHA no GCS. A saúde de cada fonte fica em `saude_fontes`.
4. **Agenda por janela:** o Cloud Scheduler roda o coletor às 03h15, 05h15 e 06h15 BRT (mais 14h15 e 20h15), e cada execução coleta só o que está vencido. Fontes mensais e semanais só rodam nos seus dias.
5. **Montador do boletim (etapa seguinte):** às 06h30, lê `nivon_observacoes`, aplica a grade do dia e a regra "último dado válido (Atualizado em DD/MM)" e gera o boletim.

## Fontes já ligadas ao coletor para o boletim

- Selic meta (BCB SGS 432): `src/nivon/sgs11_gcp.py --serie 432`.
- ANA, 4 estações: `src/nivon/ana_gcp.py`. Exige os segredos `nivon-ana-identificador` e `nivon-ana-senha` no Secret Manager.

As duas usam a cadeia comum `src/nivon/carga/cadeia_observacoes.py` (RAW por SHA no GCS → stage → MERGE em `nivon_observacoes` → readback).

## Ordem de construção proposta

1. Fontes oficiais livres que faltam no diário: ANA (4 estações), Selic SGS, Brent EIA, notícias RSS (título + link). Elas fecham Hidrologia e parte do Resumo de Mercado sem custo de licença.
2. Terça: ANP diesel, ComexStat, piso ANTT/pedágio e line-up dos portos (um porto por PR).
3. Sexta e dia 15: USDA (Crop Progress, Export Sales, WASDE), Conab, DERAL e ANTT, que já existem.
4. Cotações de bolsa (CBOT, ICE, B3), CEPEA, IMEA e fretes, com fonte pública que permita uso pessoal.

## Decisões pendentes do Bruno

1. Canal do envio das 07h30: WhatsApp, e-mail, PDF ou terminal web.
2. Formato de envio dos fretes pelo Bruno (planilha ou mensagem semanal).

## Credenciais

Já existem como secrets do GitHub: `NIVON_ANA_IDENTIFICADOR`, `NIVON_ANA_SENHA` e `AGROBR_USDA_API_KEY` (USDA FAS: PSD e Export Sales). O Cloud Run não lê secrets do GitHub. O dono copia os valores uma vez para o Secret Manager com `scripts/preparar_segredos_coletor.sh`, que pede cada valor sem exibi-lo.

Ainda não encontrados no repositório: chave NOAA, chave USDA NASS (Crop Progress) e chave EIA (Brent).
