# Ficha de fonte: ANP — matéria-prima de biodiesel

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-painel-de-produtores-de-derivados-producao-de-biocombustiveis
- **Arquivo/endpoint real:** https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-painel-de-produtores-de-derivados-producao-de-biocombustiveis/biodiesel-materia-prima.csv ; visualização oficial com conteúdo: https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-painel-de-produtores-de-derivados-producao-de-biocombustiveis/biodiesel-materia-prima.csv/view. GET CSV indisponível na ferramenta; conteúdo da visualização lido.
- **O que mede (séries) e unidade:** Matéria-prima declarada por mês/UF/produto em m³; não é tonelagem de soja nem necessariamente óleo fresco.
- **Frequência e horário de divulgação:** Mensal na série; arquivo de visualização modificado 26/09/2025, última competência visível 08/2023; atualização corrente A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Histórico completo do arquivo; primeira competência A VERIFICAR; não presumir continuidade até 2026.
- **Formato e acesso:** CSV, 268 KB anunciado, sem chave observada. Sem uso de endpoint privado de painel.
- **Exemplo de campos:** Mês/Ano,Região,Estado,Produto,Quantidade (m³)
  ```text
  08/2023,CENTRO OESTE,Goiás,ÁCIDO GRAXO DE ÓLEO DE SOJA,652
  08/2023,CENTRO OESTE,Mato Grosso,ÁCIDO GRAXO DE ÓLEO DE SOJA,956
  08/2023,CENTRO OESTE,Mato Grosso,GORDURA BOVINA,447
  ```
- **Termos de uso:** Rodapé gov.br: “Todo o conteúdo deste site está publicado sob a licença Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada.” Atribuição obrigatória; uso comercial de cópia inalterada não é vedado pela licença, mas distribuição de adaptações não é autorizada por ela; confirmar aplicabilidade aos dados e permissões legais antes de publicar derivado. https://creativecommons.org/licenses/by-nd/3.0/deed.pt-br .
- **Revisões:** Política de revisão específica A VERIFICAR; guardar snapshots e comparar chave mês/UF/produto.
- **Entidades:** UF, região e produto; não há planta na amostra.
- **Já existe no NIVON?:** Sem adaptador específico localizado.
- **Uso no NIVON:** Qual parte da matéria-prima do biodiesel de MT é óleo de soja? Separar sebo, ácido graxo e demais óleos.
- **Classificação e prioridade:** Útil P0 histórico; frescor corrente pendente.
- **Riscos:** Teste em 07/12/2026: leitura via pesquisa web; status HTTP bruto não exposto. GET direto no ambiente indisponível (falha DNS); não declarar 200 nem bloqueio do órgão. Repetir download e registrar status, tipo MIME e hash. robots.txt, Cloudflare, limites e horário A VERIFICAR; não contornar login, não confundir acesso público com licença. Custo de acesso observado: sem cobrança anunciada para páginas públicas; custo do processamento e direitos adicionais A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**CORRIGIDA (P0).** Responde 200, mas o último período é 08/2023 (desatualizado). Exemplo MT: óleo de soja 32.072 m³. Usar só como série histórica rotulada; não projetar participação atual da soja a partir dela. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.

## Pesquisa complementar (ChatGPT, 07/12/2026)

**PARCIALMENTE — 07/12/2026.** Painel oficial https://www.gov.br/anp/pt-br/centrais-de-conteudo/paineis-dinamicos-da-anp/paineis-e-mapa-dinamicos-de-produtores-de-combustiveis-e-derivados/painel-dinamico-de-produtores-de-biodiesel declara matéria-prima e produção regional. Novo ZIP listado: GET https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/pb-da-biodiesel.zip , sem corpo, modificação 23/11/2026 confirmada pelo catálogo https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/ ; bytes não recuperados, competência máxima e corte UF/região A VERIFICAR. Não usar data do arquivo como data do dado.
- Alternativa oficial: Anuário 2026, https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/anuario/anuario-estatistico-2026-dados-abertos tabela 4.14, CSV de matérias-primas **Brasil** 2016–2025, não MT. URL binária e cabeçalhos A VERIFICAR. Não inferir participação estadual de agregado nacional.
- ZIP/CSV, encoding e dicionário do ZIP A VERIFICAR; frequência mensal aparente, defasagem A VERIFICAR; anuário anual, publicado agosto/2026. Sem login indicado, limite não declarado. Licença portal CC BY-ND 3.0 https://creativecommons.org/licenses/by-nd/3.0/ ; licença específica da base A VERIFICAR.
- Amostra artificial semântica, não cabeçalho original: `ano;matéria-prima;volume\n2025;ÓLEO VEGETAL FICTÍCIO;100`; unidade e layout real A VERIFICAR.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

**APROVADA e IMPLEMENTADA (corrigida).** O ZIP novo traz a matéria-prima **por UF** e mês até 10/2026 (o ChatGPT deixou a granularidade A VERIFICAR). Em MT, 10/2026: óleo de soja 139.950 m³, óleo de algodão 8.720 m³, óleo de milho 5.353 m³. Série `anp_bio.materia_prima_biodiesel_m3`. A produção de biodiesel continua só por grande região.

## Decisão do Bruno (07/12/2026)

Licença CC BY-ND 3.0: o Bruno aceitou seguir com o uso dos dados da ANP no NIVON, inclusive em produto. Manter a atribuição "Fonte: ANP" em todo relatório.
