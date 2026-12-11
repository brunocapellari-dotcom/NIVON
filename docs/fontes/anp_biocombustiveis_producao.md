# Ficha de fonte: ANP — produção de biocombustíveis

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/producao-de-biocombustiveis
- **Arquivo/endpoint real:** https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis/producao-etanol-anidro-hidratado-m3-2012-2026.csv ; https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis/producao-biodiesel-m3-2024-2026.csv ; https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis/producao-biodiesel-m3-2005-2023.csv (nomes no índice https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis). Os dois primeiros foram abertos e a ferramenta não conseguiu ler CSV; terceiro identificado no índice, download A VERIFICAR.
- **O que mede (séries) e unidade:** Produção anidro/hidratado (m³) por UF, biodiesel B100 (m³); separação etanol de milho/cana exige matéria-prima ou série específica, não inferir pelo tipo de etanol. Pós-2021 biodiesel divulgado agregado, não prometer planta.
- **Frequência e horário de divulgação:** Mensal; arquivo atualizado 19/11/2026; horário A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Etanol 2012–2026; biodiesel 2005–2023 e 2024–2026, baixar ambos; verificar quebra de granularidade.
- **Formato e acesso:** CSV sem chave anunciada. Metadados https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis/metadados-producao-etanol.pdf e https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis/metadados-prod-biodiesel-grande-regiao.pdf.
- **Exemplo de campos:** Cabeçalho documentado: ANO; MÊS; GRANDE REGIÃO; UNIDADE DA FEDERAÇÃO; PRODUTO; PRODUÇÃO. 3–5 linhas reais A VERIFICAR (CSV inacessível).
- **Termos de uso:** Rodapé gov.br: “Todo o conteúdo deste site está publicado sob a licença Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada.” Atribuição obrigatória; uso comercial de cópia inalterada não é vedado pela licença, mas distribuição de adaptações não é autorizada por ela; confirmar aplicabilidade aos dados e permissões legais antes de publicar derivado. https://creativecommons.org/licenses/by-nd/3.0/deed.pt-br .
- **Revisões:** Metadados biodiesel classificam números como preliminares e sujeitos a ajustes; guardar competência, edição, SHA e mudança de granularidade.
- **Entidades:** UF/região; planta somente quando explicitamente publicada.
- **Já existe no NIVON?:** Nenhum adaptador específico localizado no inventário da branch; anp_lpc.py trata preço e anp_ppi.py trata PPI, não produção.
- **Uso no NIVON:** Qual a produção mensal de MT? Conta inversa de milho só após separar matéria-prima, com intervalo de rendimento.
- **Classificação e prioridade:** Útil P0 (download pendente).
- **Riscos:** Teste em 07/12/2026: leitura via pesquisa web; status HTTP bruto não exposto. GET direto no ambiente indisponível (falha DNS); não declarar 200 nem bloqueio do órgão. Repetir download e registrar status, tipo MIME e hash. robots.txt, Cloudflare, limites e horário A VERIFICAR; não contornar login, não confundir acesso público com licença. Custo de acesso observado: sem cobrança anunciada para páginas públicas; custo do processamento e direitos adicionais A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**APROVADA (P0), com correção de escopo.** Etanol: CSV por UF × mês, 2012 a 10/2026, só ANIDRO/HIDRATADO; **não separa milho de cana**, então a produção de etanol de milho em MT é estimada, não observada. Biodiesel 2024–2026: só por grande região, não por UF; MT não aparece isolado. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.

## Pesquisa complementar (ChatGPT, 07/12/2026)

**PARCIALMENTE — 07/12/2026.** Separação milho/cana: fonte oficial alternativa MAPA, https://www.gov.br/agricultura/pt-br/assuntos/sustentabilidade/agroenergia/producao , itens 005.1 e 005.2 (XLS de etanol de milho anidro/hidratado), posição 1ª quinzena de novembro/2026, página atualizada 01/12/2026; defasagem aproximada de 16 dias após fim da quinzena, não SLA. Link binário exato e granularidade por UF A VERIFICAR: interface recuperada não expôs href; não inventar. Série histórica Conab indústria: GET https://www.gov.br/conab/pt-br/atuacao/informacoes-agropecuarias/safras/series-historicas/cana-de-acucar/industria/canaseriehist-industria.xls/@@download/file (link oficial confirmado na página https://www.gov.br/conab/pt-br/atuacao/informacoes-agropecuarias/safras/series-historicas/cana-de-acucar/industria/canaseriehist-industria.xls/view ; publicação 20/08/2026, 119 KB). Download não recuperado; último período interno e colunas A VERIFICAR. A Conab divulga estimativas de etanol de milho e cana por safra/UF em seus levantamentos; preservar natureza ESTIMADO e vintage, não converter automaticamente em produção mensal observada. MAPA: natureza declarada/estimada conforme metadados a verificar. CBIO/certificação por rota não equivale a volume produzido: não converter emissão em litros.
- Painel ANP de etanol declara matéria-prima; ZIP alternativo detalhado na ficha anp_autorizacoes_plantas. Granularidade e competência do ZIP A VERIFICAR. Total mensal ANP UF × anidro/hidratado permanece referência; conta inversa só com fração milho comprovada ou cenário.
- GET, XLS binário (encoding não aplicável), sem corpo; autenticação não indicada, limites não declarados. Licença portal CC BY-ND 3.0 https://creativecommons.org/licenses/by-nd/3.0/ ; condições específicas Conab/MAPA A VERIFICAR. Frequência Conab por levantamento de safra, não quinzenal. Amostra artificial semântica: `UF;safra;matéria-prima;etanol\nMT;2026/27;MILHO;100`; unidade e nomes físicos A VERIFICAR.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

**APROVADA e IMPLEMENTADA. A separação milho × cana foi resolvida pela própria ANP:** `Etanol_MatériaPrima.csv` dá as toneladas processadas por UF e matéria-prima. Em MT, 10/2026: milho 1.404.839 t, cana 1.506.861 t, melaço 81.379 t. Produção de MT em 10/2026: 325.172 m³ de anidro e 429.958 m³ de hidratado. Séries `anp_bio.materia_prima_etanol_t` e `anp_bio.producao_etanol_m3` (OBSERVADO). O volume de etanol de milho continua ESTIMADO: toneladas de milho × fator técnico. As fontes extras foram conferidas e ficam como checagem cruzada P1, sem coletor: o XLSX quinzenal do MAPA (`ProducaoMensaldeEtanolAnidroMilho_2627_202611Q1.xlsx`, por UF, em m³) e o XLS anual da Conab (`canaseriehist-industria.xls`, com abas Etanol Anidro e Hidratado de milho por UF e safra; ESTIMADO).

## Decisão do Bruno (07/12/2026)

Licença CC BY-ND 3.0: o Bruno aceitou seguir com o uso dos dados da ANP no NIVON, inclusive em produto. Manter a atribuição "Fonte: ANP" em todo relatório.
