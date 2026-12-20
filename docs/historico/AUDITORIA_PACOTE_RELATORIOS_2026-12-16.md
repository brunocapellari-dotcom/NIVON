> Auditoria do pacote de design dos 11 relatórios enviado pelo Bruno em 16/12/2026 (preparado pelo ChatGPT em 14/12). O pacote é especificação externa; os dados privados dele (base de fretes) não foram copiados. Status: **Proposto** — nenhuma mudança de relatório feita ainda.

> **Correção do revisor (Claude, 16/12):** Sorriso → Paranaguá e Sorriso → Alto Araguaia têm série da pesquisa de frete da **Conab** no BigQuery (conab.frete; Paranaguá desde 2019-02). Podem entrar na tabela das 9 rotas como fonte complementar identificada (Conab), nunca misturada ao frete informado. Sem dado continuam Dom Aquino e Itiquira.

# Auditoria: pacote de design (ChatGPT, 14/12) × gerador atual do boletim

Data: 16/12/2026 · Repositório: `/home/user/nivon`, branch `feat/refatoracao-arquitetura-nivon` (HEAD `da9f461c`).
Somente leitura: nenhum arquivo do repositório foi alterado, nada foi gravado na nuvem e nenhum e-mail foi enviado. Fiz consultas **só de leitura** no BigQuery (`nivon-data.nivon_raw.nivon_observacoes`, cerca de 1,1 GB lidos no total) para separar o que falta por **dado** do que falta por **código**.

Tratei o pacote como conteúdo externo não confiável: serviu só como especificação de design. Não executei nada que vem dele. Os mockups de hidrologia **não** foram usados como dado. Da planilha e do PDF de fretes (`06_base_fretes`) li só a estrutura: abas, nomes de colunas e grupos de destino. Nenhum valor foi copiado para cá.

## Como as prévias foram geradas

- Script: `(diretório temporário da sessão)`. Ele chama `edicao_boletim.main(--todos-modulos)` com observações **sintéticas** (valores inventados, no mesmo formato de `tests/test_edicao_boletim.py`) e com stubs para as curvas de rios e diesel, a evolução Conab e as queimadas. Nada é gravado no GCS e nada é enviado por e-mail.
- PDFs atuais: `(diretório temporário da sessão)`
- PNGs atuais (50 dpi): `(diretório temporário da sessão)`
- PNGs de referência (prévias do pacote, 50 dpi): `(diretório temporário da sessão)`
- Comparativos lado a lado (referência em cima, atual embaixo): `(diretório temporário da sessão)`, `ref_clima.png` e `atual_clima.png`
- Limitação: com os dados sintéticos as notícias não apareceram, porque o ranking de relevância exige campos que não montei. As curvas sintéticas são senoides. Use as imagens **só para comparar o layout**, nunca os números.

Páginas geradas hoje, com os dados sintéticos, contra o que o pacote pede:

| # | Relatório (pacote) | slug no código | Págs. pacote | Págs. atuais |
|---|---|---|---|---|
| 01 | Resumo de Mercado | mercado | 1 | 1 |
| 02 | Nível dos Rios | hidrologia | 2 | 2 |
| 03 | Previsão do Tempo | clima | 4 | 4 |
| 04 | Plantio e Colheita — Brasil | safra_brasil | 2 | 2 |
| 05 | Safra e Comércio Internacional | safra_eua_argentina | 3 | **1** |
| 06 | Diesel | combustiveis | 1 | 1 |
| 07 | Fretes Rodoviários | fretes | 3 | **1** |
| 08 | Fluxo Rodoviário | fluxo_rodoviario | 1 | 1 |
| 09 | Line-up dos Portos | portos | 3 | **2** |
| 10 | Comércio Exterior | exportacao | 3 | **2** |
| 11 | Especial Mensal | especial_mensal | 4 | **2** |

## O que vale para todos os relatórios (lacunas transversais)

| Item | Pacote | Código hoje (`edicao_boletim.py`) | Tipo | Esforço |
|---|---|---|---|---|
| Cabeçalho | Faixa verde compacta (59 pt): logo à esquerda, divisor, título + subtítulo do relatório, data à direita, filete dourado de 3 pt. **Repetido em todas as páginas.** | Bloco alto, com o logo **acima** do título e o selo "Data de divulgação". Aparece só na 1ª página (`render_html`, ramo `distribuicao`). Não há subtítulo por relatório. | Código (CSS + `@page` com elemento *running* do WeasyPrint) | M |
| Rodapé | "NIVON · Inteligência em Agronegócio e Logística" · crédito · "n / N", com filete | `@bottom-left` "NIVON · relatório · data" · crédito do Secret Manager · "Página n de N" | Código | P |
| Títulos de seção | Texto em caixa alta com filete; cartão com faixa verde e cabeçalho de colunas claro | Barra `.faixa` com gradiente e emoji (o emoji sai no PDF), mais `.cartao h3` com gradiente | Código | P |
| Blocos de texto | "Comentário" por bloco, "Análise ..." por relatório, "Notas de leitura / Fontes e metodologia" | Não existem. No PDF, notas e avisos são **removidos** de propósito (`_RX_INTERNO`, decisão de 07/12) | Código + regra editorial (ver conflitos C7/C8) | M–G |
| Nomes | "Line-up dos Portos", "Comércio Exterior", "Safra e Comércio Internacional", "Fretes Rodoviários", "Fluxo Rodoviário", "Especial Mensal", "Plantio e Colheita — Brasil" | `_MODULOS`: "Line-up", "Exportação", "Safra EUA e Argentina", "Fretes", "Fluxo rodoviário (MDF-e)", "Especial mensal", "Plantio e Colheita" | Código (ajustar testes e assunto do e-mail) | P |
| Ausência ≠ zero | Nenhum dado ausente vira zero; "—" = sem dado | Em geral já é respeitado ("—", "sem dado", nunca 0). **Exceções** encontradas: (a) ferrovia mostra "sem movimento" quando falta a linha (`_tabela_ferrovia`, l. 1927), e no BigQuery `antt.tu_terminal` só tem 9 dos 11 terminais (faltam Dom Aquino e Araguari); (b) os focos INPE de 04 e 05/12 estão gravados como **0 em todas as 27 UFs**, o que indica arquivo vazio gravado como zero (coletor) | Código (a), coletor (b) | P / M |

## Matriz por relatório

Legenda de Tipo: **C** = só código do gerador; **K** = coletor ou carga (o dado existe na fonte, falta gravar ou recarregar); **D** = dado que não existe no BigQuery; **E** = decisão editorial do Bruno.

### 01 — Resumo de Mercado (pacote: aprovado, 1 pág.)
- **Pede:** 1 página, cerca de 30 cotações em 2 colunas (CBOT, ICE e B3 à esquerda; físico, câmbio e energia à direita), com cabeçalho de colunas (Produto, Contrato, Preço, Var.; no físico, Indicador, Data, Preço, Unid., Var.), até 8 notícias distintas em 2 colunas e um bloco "Análise de mercado" único.
- **Já existe:** os grupos e as duas colunas (`COLUNAS_MERCADO`, `_cotacoes`), o rótulo nome · contrato, a data só quando difere, as notícias em cartões (top 8, deduplicadas por título) e a página única.
- **Lacunas:**
  - linha de cabeçalho de colunas e coluna "Contrato" separada do nome (C, P);
  - coluna "Data" no físico, em vez da data entre parênteses (C, P);
  - bloco "Análise de mercado" (C/E, M): texto por regra, sem IA generativa, como no IVO-base de 11/12;
  - homologar a janela de 24 h das notícias e a deduplicação por evento, não só por título (C, M);
  - divergência do dólar entre tabela e notícia: só validação editorial, porque o código usa o fechamento das 17h.
- **Dado:** existe. **Risco:** baixo (layout já aprovado).

### 02 — Nível dos Rios (design aprovado com ressalva, 2 pág.)
- **Pede:** por estação, um cartão com o título "ITACOATIARA — RIO AMAZONAS"; uma faixa com Leitura (data e hora), Nível, Variação contra o dia anterior e Referência; tabela "Histórico recente" com Data, Nível, Ref. e Dif.; gráfico "Evolução anual" com as séries reais; "Comentário" por estação; "Análise hidrológica" e "Notas de leitura" no fim.
- **Já existe:** tabela de 7 dias com Nível, Limite e Diferença; gráfico anual real (`grafico_rios`, faixa 10–90%, média, mín/máx, Cota 95%, Cota 5%, inundação); 2 estações por página, na mesma ordem.
- **Lacunas:**
  - nome do rio no título (C, P);
  - faixa de leitura com a hora (`detalhe.hora_leitura` já existe) (C, P);
  - colunas renomeadas para "Ref."/"Dif.", data curta dd/mm e 1ª linha em negrito (C, P);
  - comentário por estação e análise geral (C/E, M), só por regra (alta ou queda no período, posição frente à referência);
  - nota sobre a troca de referência estiagem → cheia: a Cota 95% passa a ser outra cota, como no caso de Porto Velho, onde o pacote viu a referência mudar de 228 para 923 cm (C, P).
- **Dado:** existe (ANA desde 2010 e `ana.limite_*`). **Risco:** baixo.

### 03 — Previsão do Tempo (revisado, não homologado, 4 pág.)
- **Pede:** 4 páginas e 6 mapas (chuva dos últimos 15 dias, chuva prevista para 15 dias, temperatura máxima, umidade do ar, umidade do solo e focos), cada mapa com a tabela de cidades por região. ENSO e alertas no topo. Comentário por mapa, análise meteorológica, fontes e metodologia. Todos os municípios de 11/12. Recuperar as normais, validar ENSO e alertas e investigar os focos zerados.
- **Já existe:** praticamente toda a estrutura: 6 mapas com tabela, regiões (MT, MATOPIBA, GO/MS, PR/SC/RS etc., `REGIOES_MT/OUTRAS`), ENSO, alertas e focos por UF. Os PNGs ficaram muito parecidos com a referência.
- **Lacunas:**
  - cabeçalho em todas as páginas (transversal);
  - cartão com faixa verde por mapa (C, P);
  - comentário por mapa e "Análise meteorológica" (C/E, M);
  - focos: os zeros de 04 e 05/12 no BigQuery fazem a semana somar errado (K, M; regra: dia com 0 em todas as UFs = sem dado);
  - normais: o BigQuery tem 15 anos (2010–2024) para as 26 cidades, então `normais_clima` já deve preencher a coluna "% normal". **Não é falta de dado**, basta confirmar numa rodada real.
- **Dado:** existe; o problema dos focos é de coleta. **Risco:** médio (texto por regra).

### 04 — Plantio e Colheita Brasil (revisado, não homologado, 2 pág.)
- **Pede:** mapa por UF + curva por cultura (soja, milho 1ª, algodão), comentário por cultura, tabela "Comparação nacional" (Atual, safra anterior, média 5 anos, diferença em p.p.), análise de safra e pendência de validação. Corrigir a divergência entre mapa e gráfico da safra anterior (soja 88,8/89,6; milho 68,7/70,4; algodão 5,4/4,6).
- **Já existe:** mapa por UF (atual × anterior), curva de evolução com faixa mín–máx e média, 2 páginas.
- **Lacunas:**
  - **causa da divergência (C, P):** o mapa usa `mesma_semana_ano_anterior` publicado pela Conab, enquanto o gráfico interpola a curva da safra anterior na mesma data (`_interp` + `_desloca`). A média do mapa é a "média 5 anos" da Conab; a do gráfico usa as safras disponíveis desde 2021 (`EVOLUCAO_SAFRAS`=5, mínimo 3), que no algodão são 4. Corrigir assim: rótulo do gráfico = valor publicado, e legenda com "média de N safras" explícita, nunca "5 anos" quando N < 5;
  - tabela comparação nacional (C, P);
  - comentários (C/E, M);
  - subtítulo "semana até dd/mm" no cabeçalho (C, P).
- **Dado:** existe. **Risco:** baixo.

### 05 — Safra e Comércio Internacional (em evolução, 3 pág.)
- **Pede:**
  - pág. 1: avanço nos EUA (Atual, semana anterior, ano anterior, média 5 anos) com barras; qualidade do trigo em barra empilhada por categoria; avanço na Argentina com a variação semanal; soja argentina por província;
  - pág. 2: mapas dos EUA por estado (colheita do milho, qualidade do trigo) e mapas da Argentina por província (plantio de soja e de milho);
  - pág. 3: tabela semanal de vendas e embarques, ritmo de compromissos (% da projeção do USDA contra a média e a faixa de 5 anos), volume comprometido e principal comprador (China).
- **Já existe:** 1 página com cartões simples (Crop Progress, Export Sales e Argentina nacional).
- **Lacunas e dados (consulta no BigQuery):**
  - `usda.crop_progress` e `usda.crop_condition` têm **só 1 semana** (29/11) e só o total nacional: **faltam o histórico e os estados** (D/K);
  - `argentina.progresso_ar` tem 2 semanas e só o total nacional (8 entidades): **faltam as províncias e o histórico** (D/K);
  - `usda.compromissos_safra`, `vendas_pendentes` e `embarques_semana` só existem desde jun/2026, **sem as 5 safras anteriores**, e **não há série por comprador (China)** (D);
  - mapas dos EUA e polígonos das províncias argentinas não existem no código (C, G; malha pública);
  - a página 1 (barras com Atual, semana anterior, ano anterior e média) pode ser feita só com código, com o que já existe (C, M);
  - a tabela semanal de vendas e embarques com variação (C, P).
- **Risco:** alto. O pacote cita fontes secundárias (PampaIA, usda-reports.vercel.app, Feed & Grain), o que esbarra na política de fonte oficial (ver C6).

### 06 — Diesel (revisão pendente V3, 1 pág. obrigatória)
- **Pede:** 1 página. Duas tabelas (Estados e Polos do agronegócio) com cabeçalho em dois níveis (S-10 e S-500, cada um com Preço e Var. %), **valores centralizados**, comentário curto, 4 gráficos históricos de S-10 e S-10/S-500 só em tabela. Avaliar se a faixa P10–P90 sai, porque a base é de 3 anos.
- **Já existe:** 8 UFs e polos (14 cidades no BigQuery) lado a lado, 4 gráficos de S-10 (MT, Sorriso, Rondonópolis, Rio Verde) e 1 página.
- **Lacunas:**
  - colunas separadas de Preço e Var. % para cada combustível; hoje a variação vai junto do preço, e a do S-500 nem sempre aparece (C, P);
  - centralizar os números (`td.v` hoje alinha à direita) (C, P);
  - "R$" na célula é redundante com o cabeçalho R$/L (C, P);
  - box de comentário (C/E, P);
  - decidir se a faixa P10–P90 fica, com só 3 anos de base (E, P);
  - garantir que tudo caiba em 1 página com 14 polos (C, P: testar com dado real).
- **Dado:** existe. **Risco:** baixo.

### 07 — Fretes (reformulação pendente V3, 3 pág.)
- **Pede:**
  - pág. 1: tabela fixa das **9 rotas** (Sorriso → Rondonópolis, Dom Aquino, Itiquira, Alto Araguaia, Uberaba, Paranaguá e Santos; Sinop → Itaituba/Miritituba; Sapezal → Porto Velho) com Origem, Destino, Atual, "vs. mesmo mês do ano anterior" e "vs. média do mês", **sempre com as 9 linhas**, "—" onde não há dado; mais 2 gráficos de sazonalidade (2025, média 22–25 e 2026);
  - pág. 2: 4 gráficos de sazonalidade dos grupos de destino;
  - pág. 3: histórico por origem (Dez/25, média de dez., último mês);
  - **sem a coluna MDF-e**; unidade não presumida; grupos não desagregados.
- **Já existe:** 1 página com uma tabela por origem (Atual IMEA, mesmo mês do ano anterior, média, **MDF-e**). Sem gráfico. A lista das 9 rotas está em `config/fretes_rotas.yaml` (`rotas_prioritarias`), mas o relatório **não a usa**: mostra só as rotas que têm dado.
- **Lacunas (código):**
  - tabela das 9 rotas guiada por `rotas_prioritarias` (C, P);
  - tirar o MDF-e da tabela de preço (C, P; o pacote sugere levá-lo ao relatório de Fluxo);
  - gráficos de sazonalidade a partir de `fretes_informados.frete_historico` (C, M; o `grafico_rios.svg` pode ser adaptado);
  - página de histórico por origem (C, P).
- **Lacunas (dado, conferidas no BigQuery):**

| Rota prioritária | Histórico próprio (`frete_historico`, jan/22–jul/26) | IMEA atual (`imea.frete_graos`) |
|---|---|---|
| Sorriso → Rondonópolis | sim | sim |
| Sorriso → Dom Aquino | **não** (D) | **não** |
| Sorriso → Itiquira | **não** (D) | **não** |
| Sorriso → Alto Araguaia | **não** (D) | **não** (o IMEA só publica Canarana → Alto Araguaia) |
| Sorriso → Uberaba | só o corredor TIA/TIUB (Araguari/Uberaba), e a entidade `araguari_uberaba` **ainda não está no BigQuery**: o commit `fedec404` excluiu as linhas antigas gravadas como `araguari` e a carga não foi refeita (K: recarregar o PDF) | não |
| Sorriso → Paranaguá | **não** (D; o PDF não tem a coluna Paranaguá) | sim |
| Sorriso → Santos | sim | sim |
| Sinop → Itaituba | sim (coluna PVH/MTBA, ver C2) | **não** (o IMEA publica Sorriso → Miritituba, não Sinop) |
| Sapezal → Porto Velho | sim (coluna PVH/MTBA, ver C2) | sim |

  - O CSV semanal `fretes_informados.frete_mercado` tem **0 linhas**, e não há fonte de ofertas de transportadoras: a regra "maior valor anunciado da mesma transportadora" **não tem dado** (D). A captura de WhatsApp foi guardada em 15/12.
- **Risco:** alto (unidade, grupos e 4 rotas sem nenhum dado). Sem dado novo, 4 das 9 linhas ficam só com "—".

### 08 — Fluxo Rodoviário (bloqueio de dados municipais, 1 pág.)
- **Pede:** volume por produto (mês, ano anterior, mês anterior, variação anual e mensal), barra dentro de MT × outros estados, destinos municipais (origem MT → município/UF × produto × mês) com mapa de círculos proporcionais e evolução por destino, "Não identificado" preservado e nenhuma imputação.
- **Já existe:** saídas de MT por produto com as 3 UFs principais, chegadas por hub/terminal e fertilizantes por origem; 1 página.
- **Dado:** **o dado municipal já existe no BigQuery.** `antt_mdfe.mi_destino_t` tem 69.922 linhas, 6.359 entidades, de jul/2024 a nov/2026, com origem MT (estado) → município de destino (código IBGE, UF) × NCM8, toneladas e nº de MDF-e. Pela decisão de 11/12, a série está "fora dos relatórios até G3/G4": o bloqueio é de **homologação (gate)**, não de falta de dado. Dois pontos faltam: **não há nenhuma linha "Não identificado"** (0 linhas sem município, só 4 linhas "exterior"), então é preciso conferir se o painel publica esse grupo e se o coletor o descarta (K); e não há tabela de coordenadas municipais no repositório para o mapa (D: centroides municipais do IBGE, dado público, a incluir como referência).
- **Lacunas de código:** tabela por produto com as variações em colunas (C, P); barra dentro × fora de MT (C, P, depende de `mi_destino_t`); ranking municipal e mapa (C, M–G, depois do G3/G4).
- **Risco:** médio. Não atribuir o município a uma empresa nem tratar volume como rota real.

### 09 — Line-up dos Portos (revisão pendente V3, 3 pág.)
- **Pede:**
  - pág. 1: mapa real com círculos proporcionais (Norte/Nordeste e Sul/Sudeste), barra Exportação × Importação por porto e análise;
  - págs. 2–3: **o mesmo quadro de 7 linhas para todos os portos** (Açúcar, Soja, Milho, Farelo, DDG, Fertilizante, Diesel; Produto, Fluxo, Navios, Toneladas previstas, Espera), "—" = sem dado e 0 só quando publicado;
  - **somente o line-up, sem o bloco complementar**; esperados, atracados e concluídos separados; deduplicação por escala/DUV.
- **Já existe:** uma tabela única com rowspan (Paranaguá, Santos e **Total**, mais SFS, Santarém, Vila do Conde, Itacoatiara e Itaqui) e o bloco "Portos sem line-up público" (ANEC + PortWatch).
- **Lacunas:**
  - um quadro por porto com as 7 linhas fixas (C, P);
  - tirar o "Total" e o bloco "Portos sem line-up público": contraria a decisão de 08/12 (E, ver C5);
  - mapa com círculos (C, M; `mapa_br.projetar` + coordenadas fixas dos portos);
  - barra Exportação/Importação (C, P);
  - **esperados × atracados × concluídos (K, M):** o parser (`lineup_portos.py`) já classifica ATRACADO e DESATRACADO e lê o DUV, mas o coletor grava **só a fila** (`portos.navios`, `tonelagem`, `espera_media`, que é o que não atracou). Faltam séries por situação;
  - histórico de fila, espera e programação: o BigQuery só tem `portos.*` **desde 04/12/2026** (D: apenas o tempo resolve).
- **Risco:** médio.

### 10 — Comércio Exterior (revisão pendente V3, 3 pág.)
- **Pede:**
  - pág. 1: Secex numa **tabela única** (mês, mesmo mês do ano anterior, média 21–25, mês anterior, acumulado do ano e do ano anterior; 7 produtos) + gráfico de contribuição à variação do acumulado;
  - pág. 2: ANEC com mês e acumulado numa tabela, mais a semana por corredor em barra empilhada (Santos, Paranaguá, Arco Norte, Saldo*);
  - pág. 3: fertilizantes com volume e preço CIF **no mesmo quadro** + barra de composição;
  - SECEX e ANEC separados; gráficos que não repitam a tabela.
- **Já existe:** Secex do mês comparado e o acumulado em **tabelas separadas**, ANEC da semana, do mês e acumulado, importação e preço CIF de fertilizantes em quadros separados; 2 páginas. A lista `_EXP_PRODUTOS` já inclui óleo, algodão, açúcar e café.
- **Lacunas:**
  - juntar mês e acumulado numa tabela por fonte (C, P);
  - volume e preço no mesmo quadro (C, P);
  - gráfico de contribuição e barra empilhada (C, M);
  - "Saldo" = total − corredores, identificado como saldo e nunca atribuído a porto (C, P).
- **Dado:** a ANEC mensal só existe **desde jan/2026** (D: sem Jan–Nov/25 nem média; o pacote já prevê "—"). A ANEC semanal está parada em 15/11 (K: frescor). O fertilizante NPK aparece no pacote, e o BigQuery tem 5 entidades: ok.
- **Risco:** baixo a médio.

### 11 — Especial Mensal (reformulação pendente V2, 4 pág.)
- **Pede:**
  - pág. 1: Conab Brasil × MT (área, produtividade, produção), participação de MT, armazenagem × produção e análise, com o aviso de que capacidade estática ≠ déficit;
  - pág. 2: WASDE de soja, milho e trigo (EUA, Brasil, Argentina, Mundo) + estoque/consumo;
  - pág. 3: comercialização do IMEA em barras (safra atual × anterior), ABIOVE e ferrovia "dado não homologado";
  - pág. 4: Santos e Paraná (mês e acumulado) + gráfico de variação.
- **Já existe:** quase todos os blocos como tabelas (Conab, armazenagem, WASDE, IMEA, ABIOVE, ferrovia, Santos, Paraná), mas em 2 páginas e sem a ordem das 4 seções.
- **Lacunas:**
  - reorganizar em 4 páginas temáticas (C, M);
  - Conab Brasil e MT numa tabela só (C, P);
  - **armazenagem (C, P):** a coluna "Produção acima da capacidade (mi t)" em vermelho sugere déficit. Trocar por "Capacidade / produção (%)" e mover a diferença para uma nota de leitura;
  - **ferrovia (C, P):** "sem movimento" → "sem dado" ou "não homologado". No BigQuery faltam Dom Aquino e Araguari em `antt.tu_terminal` (K: investigar);
  - barras IMEA e ABIOVE (C, M; dado existe: `imea.comercializacao` desde 2021, ABIOVE desde 2010);
  - estoque/consumo (C, P; `usda.wasde_*` existe).
- **Risco:** médio.

## Regras explícitas do pacote: situação no código

| Regra | Situação |
|---|---|
| Fretes com 9 rotas fixas | **Não atende.** A lista existe em `fretes_rotas.yaml`, mas o relatório não a usa. 4 rotas não têm nenhum dado; Uberaba depende da recarga do corredor TIA/TIUB |
| Dado ausente nunca vira zero | Atende quase sempre. **Falha** em: ferrovia "sem movimento" e focos INPE gravados como 0 em 04 e 05/12 (coletor) |
| Line-up separado em esperados, atracados e concluídos | **Não atende.** Só a fila é gravada; precisa de coletor e de código |
| Line-up somente, sem bloco complementar | **Não atende** e conflita com a decisão de 08/12 |
| Fluxo bloqueado por dado municipal | O dado **existe** (`mi_destino_t`); o bloqueio é o gate G3/G4. Falta o "Não identificado" e a malha municipal |
| Diesel em 1 página, valores centralizados | 1 página: sim. Centralizado e com colunas Preço/Var. separadas: **não** |
| MDF-e fora da tabela de preço | **Não atende** (coluna MDF-e no relatório de fretes) |
| Não presumir a unidade do frete histórico | **Não atende:** gravado e exibido como R$/t (ver C3) |
| SECEX e ANEC distintos | Atende |
| Notícias: janela de 24 h + deduplicação | Parcial: janela "desde o dia útil anterior" e deduplicação por título |
| Eliminar páginas em branco | Sem página em branco nas prévias; verificar com dado real |

## Conflitos entre o pacote e decisões registradas no repositório

- **C1. TIA (Araguari) × "Araguari / Uberaba".**
  - Repositório (`fretes_informados.py`, BOLETIM_ESPECIFICACAO, commits `dc7cddba`/`fedec404`): **TIA = Araguari**; **"TIA / TIUB" = corredor agregado Araguari/Uberaba** (`araguari_uberaba`), sem rateio.
  - Pacote: a planilha `06_base_fretes` agrupa **TIA e TIA/TIUB juntos** no grupo "Araguari / Uberaba" ("permanecem agrupados no comparativo"). O LEIA só traz "TIA/TIUB = Araguari/Uberaba" na tabela de siglas. Ao mesmo tempo, a pág. 3 da prévia de fretes ainda rotula as linhas como "Araguari", e a pág. 1 põe "Uberaba" como rota sem dado.
  - Decisão do Bruno: TIA puro conta como Araguari ou como o grupo? E a rota prioritária "Sorriso → Uberaba" pode ser preenchida com o corredor agregado, identificado como tal?
- **C2. PVH/MTBA.**
  - Repositório: atribui o destino **pela origem** (Sapezal → Porto Velho; Sorriso e Sinop → Itaituba, exibido como "Miritituba (Itaituba/PA)").
  - Pacote: mantém o **grupo "Porto Velho / Miritituba" sem desagregar** ("não é uma cotação individual de cada destino") e mostra "Sinop → Porto Velho / Miritituba" e "Sapezal → Porto Velho / Miritituba".
  - Pela regra do próprio pacote ("não desagregar grupos"), a atribuição por origem do repositório é uma inferência. Decisão necessária.
- **C3. Unidade do frete histórico.** O repositório grava `unidade="R$/t"` e `natureza=INFORMADO`, e a decisão de 16/12 diz que o frete "já inclui pedágio". O pacote diz que o PDF não declara a unidade monetária nem a de carga, nem o produto ou a condição: "não presumir". Falta a confirmação explícita do Bruno sobre a unidade em DECISOES.md.
- **C4. Média do mês.** Pacote: usar a "média correta 22–25" (a coluna Média do PDF inclui 2026 em jan–jul). Repositório: o leitor confere a Média do PDF contra todos os anos, e o relatório calcula a média só de anos < ano da edição, o que coincide com o pacote para 2026. Só documentar.
- **C5. Line-up.**
  - Decisão de 08/12 (Bruno): incluir "Portos sem line-up público" (ANEC + PortWatch) e o Total de Paranaguá + Santos.
  - Pacote: "somente line-up, retirar cobertura complementar", sem Total.
  - Decisão de 09/12: a fila é o que não atracou. O pacote pede os três grupos de situação.
- **C6. Fontes secundárias.** O pacote usa PampaIA (Argentina), usda-reports.vercel.app e Feed & Grain (USDA). O repositório usa MAGyP oficial, ESR/ESMIS do USDA e a regra de não contornar bloqueios. Não adotar as secundárias sem decisão.
- **C7. Notas no PDF.** A decisão de 07/12 tira do PDF as notas de fonte e os avisos ("sem escritos de uso interno nem referências"). O pacote quer "Notas de leitura" e "Fontes e metodologia" no PDF.
- **C8. Comentários e análises.** O pacote tem texto interpretativo em todos os relatórios. O repositório decidiu pelo IVO-base sem IA generativa (11/12). Os textos precisam vir de regras determinísticas e factuais ou ser escritos pelo Bruno; nunca inventar causa.
- **C9. Crédito no rodapé.** O pacote escreve o nome do autor fixo no rodapé. O repositório lê o crédito do Secret Manager (`NIVON_CREDITO`) para não versionar dado pessoal. Manter o mecanismo e mudar só a posição e o estilo.
- **C10. Rotas na especificação.** Dentro do próprio repositório, BOLETIM_ESPECIFICACAO.md ainda tem a linha antiga "Rotas de frete:" com 6 rotas, além da grade com 9. Inconsistência interna a limpar.
- **C11. Nomes.** O pacote diz "Itaituba/Miritituba" e "Itaituba (Miritituba)"; o repositório decidiu "Miritituba (Itaituba/PA)". O MDF-e usa "Itaituba (Miritituba)". Unificar o rótulo exibido.
- **C12. Mockups de hidrologia.** O pacote pede para não reproduzir as curvas das imagens, e o código já usa a série real. Sem conflito; registrar que as imagens são só layout.

## Design tokens × CSS atual

| Token (pacote) | Valor | CSS atual (`_CSS`, `_PDF_CSS`, `grafico_rios`) | Muda |
|---|---|---|---|
| brand_primary | #153D2B | gradiente #0f2e1d → #1f5132 → #2f6b3d; texto escuro #17402a / #10301f | Cor sólida #153D2B no cabeçalho e nas faixas; sem gradiente |
| brand_secondary | #286143 | #2f6b3d / #1f5132 / #5f8f4e (gradiente do `h3`) | Unificar em #286143 |
| brand_accent | #C9A633 | #c9a227 (e #e5c158, #b8901f) | Ajuste fino para #C9A633 |
| text_primary / secondary | #20332A / #586B60 | #1d2a1f / #5b6b5e, #7b867d | Ajuste fino |
| table_header | #E7EFE7 | #eef3ea | Ajuste |
| table_alternate | #F1F6F1 | #fafbf6, #f6f8f3 | Ajuste |
| analysis_surface | #EEF4EF | (não existe) | Novo, para os blocos de análise |
| border | #DCE6DD | #e3e6dd, #eef0ea | Ajuste |
| increase / decrease | #247443 / #B3363D | #1b7f2a, #16702a / #c62828, #b71c1c | Ajuste (mantém verde/vermelho, decisão de 03/12) |
| series_previous | #507E9F | rios: #2a78c2 (2025) | Ajustar a paleta dos gráficos; conferir daltonismo, porque a de rios foi validada |
| series_two_years_ago | #C9A633 | rios: #c27a1a | Idem |
| missing | #A9B7AC | #9aa39b (`.sd`) | Ajuste |
| map_water / map_land | #EAF1F3 / #F1EFE7 | `figure.mapa` #f4f6f7 | Ajuste |
| Fonte | **Lato**, fallback DejaVu Sans | DejaVu Sans no PDF; Segoe UI/system no HTML | **Exige instalar `fonts-lato`** no `infra/google_cloud/Dockerfile.coletor` (hoje só `fonts-dejavu-core`). Não embutir como `data:` (o `_fetcher_sem_rede` só aceita PNG, e abrir para fonte pede revisão de segurança). Os SVGs têm `font-family` próprio, que também precisa mudar |
| Página | A4 | A4 | Igual |
| Margem | 21 pt (≈7,4 mm) em volta | 14 mm em cima, 11 mm dos lados, 15 mm embaixo | Reduzir. Com cabeçalho repetido, usar `@page` `margin-top` = 21 pt + cabeçalho |
| Cabeçalho | 59 pt de altura, filete dourado de 3 pt | cerca de 100 pt, `border-bottom:5px`, raio de 8 px | Compactar |
| Espaçamentos | coluna 8, seção 8, cartão com raio 5, célula 5 pt | grade 10 px, cartão com raio 10, células de 2 a 6 px | Normalizar |
| Rodapé | filete de 0,6 pt | sem filete | Adicionar |
| Tipografia | título 20 · subtítulo 9 · seção 11,5 · cartão 10 · cabeçalho de tabela 8,5 · corpo de tabela 9 · texto 10 · nota 7,5 · rótulo de gráfico ≥7,5 pt | corpo 9,5; cotações 7,6/7; clima 6,6–7,4; notas 6,5–7,2; escalas de mapa 5,4 pt | Vários textos ficam **abaixo do mínimo** de 7,5 pt (escalas de mapa, `table.clima.cid`, `.ntc .cat`). O pacote diz: ajustar o layout antes de reduzir o texto |
| Logo | manter o do repositório | `_LOGO` SVG inline (barras + folha) | Manter. Só reposicionar à esquerda, com divisor |

Observação: o pacote diz que os HEX são proposta e não foram aprovados um a um. A troca deve ser feita como tokens CSS (`:root{--nivon-...}`), para poder voltar atrás com uma linha.

## Plano para o teste da semana que vem (ordem de prioridade)

### Etapa 1 — só código, alto impacto (sem depender de dado novo)
1. **Tokens e moldura comum (M):** variáveis CSS com os tokens; cabeçalho compacto repetido em toda página (elemento *running* do WeasyPrint), com subtítulo por relatório; rodapé com filete e "n / N"; títulos de seção no padrão do pacote; nomes dos relatórios. Testes: `test_logo_inline...` e os textos de título. Fonte Lato: `fonts-lato` no Dockerfile, com fallback DejaVu (rebuild da imagem; pip-audit e Trivy não mudam).
2. **Ausência ≠ zero (P):** ferrovia "sem movimento" → "sem dado"; armazenagem sem a coluna vermelha de "déficit"; teste novo.
3. **Diesel (P):** cabeçalho em dois níveis, colunas Preço e Var. % para S-10 e S-500, centralizado, sem "R$" na célula; teste de 1 página com 8 UFs + 14 polos.
4. **Fretes (M):** tabela das 9 rotas guiada por `rotas_prioritarias` (sempre 9 linhas, "—" e motivo); sem MDF-e; sazonalidade de `frete_historico` (2025, média 22–25, 2026 até o último mês); página de histórico por origem. **Antes**, o Bruno decide C1–C3; até lá, rotular a unidade como "valor informado" e não como "R$/t".
5. **Line-up (P–M):** um quadro por porto com 7 linhas fixas; barra Exportação/Importação; mapa com círculos (`mapa_br`). Total e bloco complementar só depois da decisão C5 (deixar atrás de uma opção).
6. **Rios (P):** título com o rio, faixa de leitura (data e hora, nível, variação, referência), colunas Ref./Dif.
7. **Plantio (P):** mesma referência no mapa e no gráfico (valor publicado), "média de N safras" e tabela comparação nacional.
8. **Comércio Exterior (M):** Secex mês + acumulado numa tabela; fertilizantes volume + preço juntos; contribuição e barra por corredor com "Saldo".
9. **Especial (M):** 4 páginas temáticas; Conab Brasil e MT numa tabela; barras IMEA e ABIOVE; estoque/consumo.
10. **Mercado (P):** cabeçalho de colunas e coluna Data no físico.

### Etapa 2 — código + regra editorial (precisa do OK do Bruno)
11. Blocos "Comentário" e "Análise" por **regra determinística** (C8) e "Notas de leitura" no PDF (C7), um relatório piloto primeiro (Rios ou Diesel).
12. Safra Internacional, pág. 1 (barras USDA e Argentina com o dado que existe) e pág. 3 (tabela semanal ESR).

### Etapa 3 — coletor ou carga (K), em paralelo
13. Recarregar `fretes_informados` para gravar `araguari_uberaba` (depois de C1).
14. INPE: dia com 0 em todas as UFs = sem dado (não gravar zero); reprocessar 04 e 05/12.
15. Line-up: séries por situação (esperados, atracados, concluídos) com deduplicação por DUV/escala, usando o parser que já existe.
16. `antt.tu_terminal`: investigar a falta de Dom Aquino e Araguari. ANEC semanal parada em 15/11.
17. MDF-e municipal: conferir "Não identificado" no painel e no coletor; centroides IBGE como referência pública; depois, G3/G4 para liberar o Fluxo municipal.

### Fora do teste (D: dado inexistente)
- Fretes Sorriso → Dom Aquino, Itiquira, Alto Araguaia e Paranaguá (nem histórico nem IMEA); ofertas de transportadoras; CSV semanal `frete_mercado` vazio.
- USDA por estado e histórico do Crop Progress e Condition; províncias argentinas e histórico; compromissos de 5 safras e comprador (China).
- Histórico do line-up (só existe desde 04/12); ANEC mensal antes de 2026.

### Verificação antes de declarar pronto
- Gerar os 11 PDFs com dado real (rodada `--todos-modulos`), renderizar cada página e comparar com `ref_png` e com as regressões conhecidas: página em branco, corte, texto menor que 7,5 pt, sobreposição. Rodar `tests/test_edicao_boletim.py` inteiro e, pela política do repositório, o gate integral antes do merge.
