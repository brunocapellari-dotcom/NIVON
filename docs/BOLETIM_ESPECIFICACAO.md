# Boletim Diário de Inteligência de Mercado e Logística (Agro)

Especificação do produto definida pelo Bruno em 03/12/2026. Esta especificação passa a orientar o que o NIVON coleta.
O catálogo legível por máquina está em `config/boletim_catalogo.v1.json` e é verificado por `tests/test_boletim_catalogo.py`.

## Produto

- Público: tradings e transportadoras.
- Envio diário às **07h30 (Brasília)**. Toda coleta precisa estar concluída até 06h30, deixando uma hora de folga.
- Regra visual: variação % positiva em verde e negativa em vermelho.
- Contingência: se uma fonte falhar, mostrar o último dado válido com `(Atualizado em DD/MM)`. Ausência de dado nunca vira zero.

## Grade semanal

| Dia | Módulos |
|---|---|
| Todos | Resumo de Mercado + Hidrologia (fixos) |
| Segunda | Meteorologia (INMET/CPTEC/Agritempo) + Rodovias BR-163/BR-364 (DNIT/PRF) |
| Terça | Line-up dos portos Santos, Paranaguá, Barcarena, Itaqui, Santarém e Rio Grande (por produto, com tempo de espera); ritmo de exportação Secex; diesel ANP S-10/S-500 (MT, PA, RO, MS, GO, MG, SP, PR); fretes de 6 rotas (frete de mercado, variação semanal, piso ANTT R$/t, pedágio) |
| Quarta | Colheita/plantio (Conab, IMEA, DERAL) |
| Quinta | Meteorologia |
| Sexta | USDA Crop Progress, Bolsa de Cereales de Buenos Aires, USDA Export Sales |
| Dia 15 (especial) | IMEA comercialização e O&D MT, WASDE, levantamento Conab, Secex mensal + média ANP, ANTT SIADE Rondonópolis→Santos + tarifa-teto, BI TRC/MDF-e |

**Resumo de Mercado (diário):** CBOT soja/milho/trigo (1º e 2º contratos), ICE café/algodão/açúcar, CEPEA soja Paranaguá/milho/açúcar, IMEA soja/milho Sorriso e algodão, prêmio da soja em Paranaguá, paridade MT (IMEA), dólar comercial (17h) + PTAX, etanol B3, Brent, Selic/DI futuro e 8 notícias via RSS (Notícias Agrícolas, Canal Rural, Agrolink, MAPA).

**Hidrologia (diária):** estações ANA 16030000 Itacoatiara, 15400000 Porto Velho, 17730000 Itaituba e 17900000 Santarém.

**Rotas de frete:** Sorriso→Rondonópolis, Sorriso→Santos, Sorriso→Paranaguá, Sorriso→Uberaba, Sinop→Miritituba e Sapezal→Porto Velho.

## Situação em 03/12/2026 (28 itens)

- **Já no coletor de produção:** PTAX, Conab, ANTT ferrovia e marítimo. O marítimo cobre hoje só Imbituba, que não está no boletim.
- **Há código, mas fora do coletor:** CEPEA, Secex/ComexStat, diesel ANP, ANA (falta configurar as 4 estações), INMET, CPTEC e MDF-e. O IMEA só tem validação, sem coleta.
- **Sem código:** CBOT, ICE, etanol B3, DI futuro, Brent, notícias RSS, prêmio, paridade, line-up dos 6 portos, DNIT/PRF, Agritempo, fretes de mercado, piso ANTT/pedágio, DERAL, USDA (Crop Progress, Export Sales, WASDE) e Bolsa de Cereales.

## Bloqueios de direitos (antes de vender o boletim)

O boletim é um produto comercial. Por isso, várias fontes não podem ser republicadas sem licença:

| Fonte | Situação |
|---|---|
| CBOT (CME), ICE, etanol B3, DI futuro B3, dólar de fechamento 17h | Dado de bolsa: a redistribuição exige licença paga de market data. Sites gratuitos (Yahoo, Investing) não autorizam republicar. |
| CEPEA | Licença CC BY-NC 4.0, que proíbe uso comercial. É preciso autorização do CEPEA ou ficar sem esse dado. |
| IMEA, Agritempo, Bolsa de Cereales, prêmio de Paranaguá | Termos de uso a verificar; pedir autorização por escrito. |
| CPTEC via BrasilAPI | Agregador declarado não comercial; usar a fonte primária. |
| Notícias RSS | Publicar somente título + link, nunca o texto. |
| Fretes de mercado | Não há fonte oficial gratuita. Opções: SIFRECA/ESALQ-LOG (paga), frete do IMEA (termos) ou pesquisa própria com transportadoras. |

Fontes oficiais livres, sem bloqueio de direitos: PTAX/Selic (BCB), ANA, INMET, ANP, ComexStat, Conab, DERAL, ANTT, DNIT/PRF, autoridades portuárias e USDA (NASS, FAS e OCE; algumas APIs exigem chave gratuita).

## Desenho do coletor novo

O coletor atual (`src/nivon/carga/registro_fontes.py`) tem 4 fontes escritas à mão. Na proposta, ele passa a ser guiado pelo catálogo:

1. **Catálogo como fonte da necessidade:** `config/boletim_catalogo.v1.json` diz, para cada item, o módulo, a frequência, a fonte, o horário-limite e os direitos. Um item com `status: pronto` exige código existente e direitos resolvidos; o teste bloqueia o contrário.
2. **Um adaptador por fonte, com contrato único:** cada adaptador recebe o contexto e devolve linhas com `fonte`, `serie`, `valor`, `unidade`, `data_referencia`, `data_publicacao`, `data_coleta`, `classe` (OBSERVADO etc.) e o hash do bruto. O adaptador reaproveita os módulos que já existem em vez de reescrevê-los.
3. **Tabela única para o boletim:** `nivon_core.boletim_series` (idempotente por fonte+serie+data_referencia), mais `saude_fontes`, que já existe.
4. **Agenda por janela:** o Cloud Scheduler roda o coletor às 03h30, 05h00 e 06h00 BRT, e cada execução coleta só o que está vencido. Fontes mensais e semanais só rodam nos seus dias.
5. **Montador do boletim (etapa seguinte):** às 06h30, lê `boletim_series`, aplica a grade do dia e a regra "último dado válido (Atualizado em DD/MM)" e gera o boletim.

## Ordem de construção proposta

1. Fontes oficiais livres que faltam no diário: ANA (4 estações), Selic SGS, Brent EIA, notícias RSS (título + link). Elas fecham Hidrologia e parte do Resumo de Mercado sem custo de licença.
2. Terça: ANP diesel, ComexStat, piso ANTT/pedágio e line-up dos portos (um porto por PR).
3. Sexta e dia 15: USDA (Crop Progress, Export Sales, WASDE), Conab, DERAL e ANTT, que já existem.
4. Fontes com licença (CBOT, ICE, B3, CEPEA, IMEA, fretes), depois da decisão comercial do Bruno.

## Decisões pendentes do Bruno

1. Canal do envio das 07h30: WhatsApp, e-mail, PDF ou terminal web.
2. Orçamento de licença de market data (CBOT/ICE/B3) ou boletim sem esses preços.
3. Pedir autorização ao CEPEA e ao IMEA ou retirar esses itens.
4. Fonte dos fretes de mercado: SIFRECA paga, IMEA ou pesquisa própria.
5. Chaves gratuitas a criar em nome do NIVON: ANA HidroWebService, USDA NASS, USDA FAS e EIA.
