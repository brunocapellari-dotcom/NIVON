# Fatores técnicos — conta inversa (pacote E, 07/12/2026)
Status: proposta para homologação; nenhuma constante operacional aprovada. Valores de fontes diferentes são cenários, não intervalo estatístico nem combinação automática. Preservar ano, tecnologia, umidade, unidade original, referência e versão.

## Etanol de milho
| Fonte e ano | Etanol L/t grão | DDG/DDGS kg/t grão | WDG kg/t grão | Óleo |
|---|---:|---:|---:|---|
| Embrapa, estudo RenovaCalc dez/2025, tabela 1 p.13 | 380–440 | 212 (DDG) | A VERIFICAR | 17–22 L/t |
| USDA AMS, National Weekly Grain Co-Products Report, 03/06/2024, p.5 | 424,72 derivado (2,85 gal/bu; corrigido 07/12) | 294,64 (seco, 10% umidade) | 883,93 (65–70% umidade) | 10,71 kg/t |
| IEA-SP, 2018, levantamento nas usinas | cerca de 400 | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| SEMADESC-MS, 2023, projeto Neomille | cerca de 420 (declaração); 425 (capacidade nominal derivada) | 258,33 (projeto) | A VERIFICAR | 18,33 L/t (projeto) |

Referências:
- Embrapa/ANP, tabela conferida visualmente: https://www.gov.br/anp/pt-br/assuntos/renovabio/arq/arquivos-estudos-relatorio-e-seminarios/ramos-sorgo-granifero-renovacalc_dez_2025.pdf/@@download/file#page=13 ; o estudo cita Kumar & Singh (2016) e UNEM (2025).
- USDA AMS, tabela conferida visualmente: https://esmis.nal.usda.gov/sites/default/release-files/v979w928g/2j62tv32n/wp98b829n/AMS_3618.PDF#page=5 ; original milho: 2,85 gal/bu; DDG 16,5 lb/bu; WDG 49,5 lb/bu; óleo 0,6 lb/bu. Conversão usando 56 lb/bu de milho, 0,45359237 kg/lb e 3,785411784 L/gal US: https://www.ers.usda.gov/data-products/oil-crops-yearbook/documentation ; valores derivados, não dados industriais de MT.
- IEA: https://iea.agricultura.sp.gov.br/out/LerRea.php?codTexto=14464
- SEMADESC: https://www.semadesc.ms.gov.br/obra-da-neomille-em-maracaju-avanca-e-usina-de-etanol-de-milho-entra-em-operacao-ate-o-fim-de-2023/ ; metas anuais 1,2 milhão t milho, 510 mil m³ etanol, 310 mil t DDG, 22 mil m³ óleo. São projetadas, não realização.
- UNEM: domínio etanoldemilho.com.br/produtos/ apresentou conteúdo alheio à associação na abertura de 07/12/2026. Não utilizar esse endereço diretamente; buscar publicação institucional autenticada. Fator já citado em estudo Embrapa preservado como referência daquele estudo.

Fórmula: milho_t = etanol_milho_m3 × 1000 / rendimento_L_t. Com o intervalo Embrapa, limite inferior divide por 440 e superior por 380; não atribuir produção de etanol de cana/sorgo a milho. DDG, DDGS e WDG não devem ser somados como produção simultânea sem composição da planta. Conversão da matéria seca: massa_seca = massa_úmida × (1 − umidade); água e solúveis variam. Óleo em L só converte a kg com densidade e temperatura documentadas. DDGS específico Brasil, WDG Brasil e densidade do óleo: A VERIFICAR.

## Esmagamento de soja
USDA AMS 03/06/2024, mesmo relatório p.5: coeficientes comerciais 46,5 lb farelo, 11,8 lb óleo e 4 lb casca por bushel de soja (60 lb). Conversão individual: 775; 196,67; 66,67 kg/t, respectivamente. A soma excede 1 t: **não é balanço de massa fechado**; pode refletir bases comerciais distintas, umidade ou sobreposição da casca com farelo. Não aplicar conjuntamente sem reconciliação industrial. USDA ERS, agosto/2023: 11,92 lb óleo/bu de soja, equivalente a 198,67 kg/t; fonte https://www.ers.usda.gov/data-products/price-spreads-from-farm-to-consumer/documentation . Não confundir participação no valor econômico com rendimento físico.
Faixa das duas referências de óleo: 196,67–198,67 kg/t, não faixa agronômica de MT. Farelo e casca: pontos de referência AMS, faixa local A VERIFICAR. Propor reconstrução mensal usando produção física de óleo/farelo e esmagamento ABIOVE somente se direitos autorizarem. Balanço: entradas = produtos + perdas + variação de estoques + ajuste de água, com matéria seca consistente. Nunca inferir toneladas esmagadas somente da exportação de farelo, pois há consumo doméstico, estoques e fluxos interestaduais.

## Biodiesel
MME, FAQ 8, acesso 07/12/2026 (ano da publicação A VERIFICAR): regra geral em transesterificação, 100 kg óleo + 10 kg álcool → 100 kg biodiesel + 10 kg glicerina. https://www.gov.br/mme/pt-br/assuntos/secretarias/petroleo-gas-natural-e-biocombustiveis/biodiesel/perguntas-frequentes . Fator de referência mássico 1 kg óleo/kg B100; não confundir com volume. Óleo_kg/m³_B100 = densidade_B100_kg/m³ / rendimento_mássico. Densidade e rendimento por rota/planta e temperatura de referência: A VERIFICAR na especificação ANP https://www.gov.br/anp/pt-br/assuntos/producao-e-fornecimento-de-biocombustiveis/biodiesel/especificacao-do-biodiesel . Usar insumos efetivamente reportados na ANP quando disponíveis. Nem todo biodiesel é óleo de soja.

## Ração
| Espécie/fase | Valor de referência | Fonte e ressalvas |
|---|---|---|
| Bovino adulto | 2,5% do peso vivo/dia em matéria seca, exemplo 400 kg → 10 kg MS/dia | Embrapa Gado de Corte, SAC nutrição, 2016, https://cloud.cnpgc.embrapa.br/sac/category/nutricao-animal/page/4/ ; não é medição de confinamento e não vale para todas as fases. |
| Suíno crescimento | 1,9 kg ração/cabeça/dia | Embrapa 500 perguntas, edição indexada 2014, pergunta 148, https://www.atermaisdigital.cnptia.embrapa.br/web/suinos/listagem-perguntas-e-respostas?delta=150 . |
| Suíno terminação | 3,1 kg/cabeça/dia | mesma fonte. |
| Frango misto, 1–7 dias | 192,63 g/ave/semana | Embrapa, estudo de custo Brasil/Argentina, tabela 9, referência Ávila 1992, p.55; https://www.infoteca.cnptia.embrapa.br/bitstream/doc/433669/1/doc45.pdf#page=57 ; visual conferido, histórico, não linhagem atual. |
| Frango misto, 8–14; 15–21 dias | 326,01; 527,77 g/ave/semana | mesma tabela |
| Frango misto, 22–28; 29–35; 36–42 dias | 741,04; 977,92; 995,02 g/ave/semana | mesma tabela |
| Frango Embrapa 021, 42 dias | potencial 2,450 kg peso e CA 1,8 kg/kg ganho | https://www.atermaisdigital.cnptia.embrapa.br/web/frango/manejo/iluminacao ; ano A VERIFICAR; não multiplicar pelo peso final sem descontar peso inicial. |

Bovino confinamento por adaptação/crescimento/terminação, suíno creche e fases atuais por genética, frango curva contemporânea: A VERIFICAR. Não transformar números históricos em recomendação nutricional. Demanda = soma de animais-dia por fase × consumo da fase × inclusão do ingrediente; ajustar base natural/MS, mortalidade, animais vivos, perdas, umidade e dieta. Abate trimestral não é estoque animal nem número de animais-dia. Milho, farelo, DDG têm substituição não 1:1, depende de formulação e análise bromatológica.

## Capacidades e definições
- ANP autorização: teto administrativo conforme ato, produto, unidade e vigência. Não prova capacidade física, atividade nem produção. Ver fichas anp_autorizacoes_plantas e anp_biocombustiveis_producao.
- Instalada: capacidade de projeto/equipamento em regime especificado; ABIOVE/UNEM podem empregar conceitos diferentes. Conferir metodologia de cada edição antes de equiparar.
- Efetiva: capacidade utilizável dadas paradas, turno, manutenção, gargalos e insumos; só calcular com evidência específica e intervalo; não assumir percentual arbitrário.
- Realizada: produção declarada/medida no período, com revisão ANP; não é capacidade. Utilização = produção realizada / capacidade comparável × dias aplicáveis, explicitando mudanças de autorização no mês; não somar capacidade diária sem dias.
- CONAB SICARM: capacidade estática de armazenagem, não giro anual nem espaço livre.

Gate: Claude confirma fonte original, unidade, definição e versão; audita balanço de massa com dados de plantas autorizadas; publica apenas estimativa com faixa de cenários. Nenhuma estimativa se etanol por matéria-prima ou ração por população/fase não estiver disponível. Faltam fatores locais validados; não selecionar uma versão por conveniência.

## Homologação (Claude, 07/12/2026)

Aritmética conferida: 2,85 gal/bu = **424,72 L/t** (corrigido; o texto dizia 424,1); DDG 16,5 lb/bu = 294,64 kg/t; WDG 49,5 lb/bu = 883,93 kg/t; óleo 0,6 lb/bu = 10,71 kg/t; Neomille 510.000 m³ / 1,2 Mt = 425 L/t, DDG 258,33 kg/t, óleo 18,33 L/t. Soja AMS: 775 / 196,67 / 66,67 kg/t. A soma passa de 1 t porque a casca se sobrepõe ao farelo 44%, então farelo+óleo = 971,7 kg/t; usar farelo e óleo, nunca somar a casca. Biodiesel MME 100+10 → 100+10 conferido. A seção **Ração** fica FORA DO ESCOPO (pecuária removida pela diretriz de 07/12/2026). Nenhum fator é constante operacional; todos entram como cenário com fonte e ano.
