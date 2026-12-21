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
| Rios (ANA telemetria pública) | seg–sex | última leitura válida de cada dia para comparação semanal |
| Clima + ENSO | seg, qui | previsões 7/15 dias; NOAA ONI mensal |
| Line-up dos portos | ter | agências/autoridades atualizam no início da semana |
| Exportação (Secex) e fertilizantes | especial mensal | ANEC no line-up de terça |
| Combustíveis (ANP) | ter | levantamento semanal publicado na sexta/segunda |
| **Fretes** | ter | IMEA (frete atual), tabela mensal do Bruno (histórico) e MDF-e (volume da rota) |
| Plantio e Colheita (Conab progresso, mapas por produto) | qua | Conab publica na segunda/terça |
| Safra EUA/Argentina | sex | Crop Progress (seg), Export Sales (qui), MAGyP (qui) |
| Especial mensal + **Fluxo rodoviário (MDF-e)** | dia 15 | WASDE, Conab, IMEA comercialização, ANTT SIADE e painel MDF-e (mês fechado) |

**Line-up dos portos (terça, até três páginas).** O mapa representa a fila de navios ainda não atracados. A programação por porto mostra exportações e importações por mês previsto, com espera média. A comparação em mil toneladas traz a programação do mês acima do movimento observado no mesmo mês do ano anterior, por produto e sentido. Para exportações, usar primeiro a URF de despacho da Secex, que pode diferir do terminal. Para importações e exportações sem URF disponível, identificar a APS (Santos) ou a APPA (Paranaguá e Antonina em conjunto). Sem base, escrever “sem dado”.

**ANEC Shipment Flow (uso interno).** Mostrar os sete dias da semana publicada, os volumes por corredor em cores e o gráfico semanal do ano por produto. Comparar o total publicado com sete dias antes, a mesma semana ISO de início no ano anterior e a média dessa semana nos anos anteriores disponíveis, com a contagem por produto. Identificar programação projetada e embarques informados. No quadro mensal, comparar por competência e acumular de janeiro até o mês de referência somente quando todos os meses estiverem presentes. Sem série anterior gravada, manter a lacuna. O [inventário de histórico](DEPLOY_CLOUD_SHELL.md) registra que o coletor dispõe de 2026 em diante e que o ano anterior aparece como imagem no PDF. Não somar a ANEC ao line-up ou à Secex.

**Fretes (terça):** uma tabela por origem (Sorriso, Sinop, Sapezal, Querência, Rondonópolis) com frete atual IMEA, mesmo mês do ano anterior e média do mesmo mês nos anos anteriores (tabela "MT Históricos" informada pelo Bruno, PDF privado em `gs://nivon-data-raw-2026/entrada/fretes/`, nunca no GitHub) e volume MDF-e da rota no último mês. Códigos da tabela: TRO = Rondonópolis, STOS = Santos, TIA = Araguari, TIA / TIUB = corredor agregado Araguari/Uberaba (sem rateio entre as cidades), PVH/MTBA = Porto Velho (Sapezal) ou Miritituba/Itaituba (Sorriso e Sinop), TIPA = Palmeirante. CSV semanal opcional no contrato de `config/fretes_rotas.yaml` (série `frete_mercado`).

**Fluxo rodoviário (dia 15):** painel MDF-e da ANTT, origem só em MT/RO/PA, produtos soja, milho e farelo, destinos Rondonópolis, Dom Aquino, Alto Araguaia, Itiquira, Itaituba (Miritituba), Santarém, Porto Velho, Rio Verde, São Simão (GO), Araguari, Uberaba, Santos/Guarujá, Paranaguá, São Francisco do Sul, Barcarena e Palmeirante.

**Resumo de Mercado (diário):** CBOT soja/milho/trigo (1º e 2º contratos), ICE café/algodão/açúcar, CEPEA soja Paranaguá/milho/açúcar, IMEA soja/milho Sorriso e algodão, prêmio da soja em Paranaguá, paridade MT (IMEA), dólar comercial (17h) + PTAX, etanol B3, Brent, Selic/DI futuro e 8 notícias via RSS (Notícias Agrícolas, Canal Rural, Agrolink, MAPA).

**Hidrologia (diária):** estações ANA 16030000 Itacoatiara, 15400000 Porto Velho, 17730000 Itaituba e 17900000 Santarém.

**Rotas de frete:** Sorriso→Rondonópolis, Sorriso→Santos, Sorriso→Paranaguá, Sorriso→Uberaba, Sinop→Miritituba e Sapezal→Porto Velho.

## Situação em 03/12/2026 (28 itens)

- **Já no coletor de produção:** PTAX, Conab, ANTT ferrovia e marítimo. O marítimo cobre hoje só Imbituba, que não está no boletim.
- **Há código, mas fora do coletor:** CEPEA, Secex/ComexStat, diesel ANP, INMET, CPTEC e MDF-e. O IMEA só tem validação, sem coleta.
- **Sem código:** CBOT, ICE, etanol B3, DI futuro, notícias RSS, prêmio, paridade, line-up dos 6 portos, DNIT/PRF, Agritempo, fretes de mercado, piso ANTT/pedágio, DERAL, USDA (Export Sales, WASDE) e Bolsa de Cereales.

### Código que já existe fora da `main` do NIVON (levantado em 03/12/2026)

Antes de escrever qualquer coletor, reaproveitar estes. Nenhum roda em produção hoje.

| Item do boletim | Onde já existe | Status lá |
|---|---|---|
| Line-up Santos, Paranaguá, Vila do Conde (Barcarena), Santarém, Itaqui | AgroLogMT `collector/official_lineup_html.py`, `official_lineup_pdf.py`, `lineup_normalizer.py`, `config/maritime_lineup_sources.v1.json` | gated (Rio Grande ausente) |
| WASDE | AgroLogMT `collector/usda_wasde.py` | gated |
| USDA Export Sales, PSD | AgroLogMT registry `usda_fas_export_sales`, `usda_fas_psd` | gated |
| INMET, CPTEC | AgroLogMT `collector/inmet_daily.py`, `cptec_forecast.py` | planned |
| ANP diesel | AgroLogMT registry `anp_diesel`; branches NIVON `anp_resumo_lpc.py` | gated |
| Selic | branches NIVON `bcb_sgs_selic.py` | não integrado à main |
| Notícias | branches NIVON `coleta_web.py`, `historico_noticias.py` | não integrado à main |
| NOAA | branches NIVON `fontes_abertas_lote.py` | só consulta pontual |
| Bolsa de Cereales, NOAA CPC | AgroLogMT registry | planned, sem código |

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
- ANA, quatro estações desde 04/12/2026. O adaptador `ana_telemetria` consulta a telemetria pública sem login. A série consistida do HidroWebService é separada.
- USDA Crop Progress. Desde 10/12/2026, `usda` lê o ZIP semanal do NASS no arquivo público ESMIS, sem chave.
- Brent spot. O adaptador `brent_eia` consulta a série diária RBRTE na EIA API v2. A série é reserva identificada do futuro BZ=F.

A cadeia comum preserva o RAW por SHA no GCS e faz stage, MERGE em `nivon_observacoes` e leitura de conferência.

## Ordem de construção proposta

1. Resumo de Mercado diário com Selic SGS, Brent e notícias RSS (título + link).
2. Terça: ANP diesel, ComexStat, piso ANTT/pedágio e line-up dos portos (um porto por PR).
3. Sexta e dia 15: USDA (Crop Progress, Export Sales, WASDE), Conab, DERAL e ANTT, que já existem.
4. Cotações de bolsa (CBOT, ICE, B3), CEPEA, IMEA e fretes, com fonte pública que permita uso pessoal.

## Decisões pendentes do Bruno

1. Canal do envio das 07h30: WhatsApp, e-mail, PDF ou terminal web.
2. Formato de envio dos fretes pelo Bruno (planilha ou mensagem semanal).

## Credenciais

O Cloud Run lê as chaves do Secret Manager. Use `scripts/preparar_segredos_coletor.sh` para configurar `AGROBR_USDA_API_KEY` (USDA FAS, PSD e Export Sales) e acrescente `NIVON_EIA_API_KEY` como argumento para incluir o Brent spot.

A telemetria pública da ANA e o Crop Progress do NASS dispensam credenciais.
