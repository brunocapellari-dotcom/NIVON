# Ficha de fonte: ANP — capacidade autorizada de plantas

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://www.gov.br/anp/pt-br/centrais-de-conteudo/paineis-dinamicos-da-anp/paineis-e-mapa-dinamicos-de-produtores-de-combustiveis-e-derivados/painel-dinamico-de-produtores-de-etanol
- **Arquivo/endpoint real:** https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-painel-de-produtores-de-derivados-producao-de-biocombustiveis/e-etanol-capacidade.csv ; https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-painel-de-produtores-de-derivados-producao-de-biocombustiveis/biodiesel-capacidade.csv ; visualizações abertas https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-painel-de-produtores-de-derivados-producao-de-biocombustiveis/e-etanol-capacidade.csv/view e https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-painel-de-produtores-de-derivados-producao-de-biocombustiveis/biodiesel-capacidade.csv/view. CSV bruto não acessível nesta ferramenta.
- **O que mede (séries) e unidade:** Capacidade autorizada anidro/hidratado ou biodiesel em m³/d por instalação/CNPJ; situação autorização vigente precisa de cadastro/ato oficial (não presente no exemplo). Não somar automaticamente capacidades alternativas.
- **Frequência e horário de divulgação:** Mensal no histórico; visualizações atualizadas 26/09/2025; hora A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Etanol contém 03/2018; biodiesel contém 08/2018; primeiro mês integral e arquivo atualizado A VERIFICAR.
- **Formato e acesso:** CSV, metadados https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-painel-de-produtores-de-derivados-producao-de-biocombustiveis/etanol-capacidade.pdf e https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-painel-de-produtores-de-derivados-producao-de-biocombustiveis/biodiesel-capacidade.pdf. Sem chave observada.
- **Exemplo de campos:** Projeção de 4 campos públicos de linhas reais (sem CNPJ na amostra), biodiesel m³/d:
  ```text
  08/2023;CARAMURU ALIMENTOS S/A;SORRISO;285
  08/2023;ADM DO BRASIL LTDA;RONDONOPOLIS;1352
  08/2023;FIAGRIL LTDA;LUCAS DO RIO VERDE;563
  ```
  Cabeçalho bruto: Mês/Ano,Razão Social,CNPJ,Região,Estado,Município,Capacidade Produção Biodiesel (m³/d).
- **Termos de uso:** Rodapé gov.br: “Todo o conteúdo deste site está publicado sob a licença Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada.” Atribuição obrigatória; uso comercial de cópia inalterada não é vedado pela licença, mas distribuição de adaptações não é autorizada por ela; confirmar aplicabilidade aos dados e permissões legais antes de publicar derivado. https://creativecommons.org/licenses/by-nd/3.0/deed.pt-br .
- **Revisões:** Capacidade pode mudar por autorização; snapshot por mês, ato, data de coleta e SHA; ausência não equivale a revogação.
- **Entidades:** CNPJ de estabelecimento PJ, município/UF; código IBGE por correspondência validada; situação/ato e coordenada A VERIFICAR.
- **Já existe no NIVON?:** Sem adaptador específico localizado; cadastro mestre previsto no roadmap.
- **Uso no NIVON:** Onde estão os polos industriais e sua capacidade autorizada? Capacidade não é produção; utilização requer denominador e dias de operação.
- **Classificação e prioridade:** Útil P0; vigência atual A VERIFICAR.
- **Riscos:** Teste em 07/12/2026: leitura via pesquisa web; status HTTP bruto não exposto. GET direto no ambiente indisponível (falha DNS); não declarar 200 nem bloqueio do órgão. Repetir download e registrar status, tipo MIME e hash. robots.txt, Cloudflare, limites e horário A VERIFICAR; não contornar login, não confundir acesso público com licença. Custo de acesso observado: sem cobrança anunciada para páginas públicas; custo do processamento e direitos adicionais A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**CORRIGIDA (P0).** Os CSVs de capacidade (biodiesel e etanol) respondem 200, mas o último período é 08/2023. Servem como cadastro de plantas (CNPJ, município, capacidade autorizada), não como série corrente. Amostra MT: 22 linhas de etanol somando 37.124 m³/d (anidro+hidratado) e 17 plantas de biodiesel com 8.147 m³/d. Rotular `data_referencia` como 08/2023 e nunca como capacidade atual. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.

## Pesquisa complementar (ChatGPT, 07/12/2026)

**PARCIALMENTE — 07/12/2026.** Novas publicações oficiais localizadas, não confundir data de atualização com competência. Biodiesel: GET https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/pb-da-biodiesel.zip (arquivo listado em https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/ , atualizado 23/11/2026; download binário não recuperado). Etanol: GET https://www.gov.br/anp/pt-br/assuntos/producao-e-fornecimento-de-biocombustiveis/etanol/arquivos-etanol/pb-da-etanol.zip (arquivo identificado no catálogo https://www.gov.br/anp/pt-br/assuntos/producao-e-fornecimento-de-biocombustiveis/etanol/arquivos-etanol ; última modificação indicada 19/10/2026; painel anuncia 19/11/2026, verificar se aponta ao mesmo arquivo). Painel de autorizações atualizado 04/12/2026: https://www.gov.br/anp/pt-br/assuntos/producao-e-fornecimento-de-biocombustiveis/autorizacao-para-producao-de-biocombustiveis . Não coletar XHR do Power BI.
- Alternativa oficial anual: https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/anuario/anuario-estatistico-2026-dados-abertos seção 4, CSV tabela 4.10, capacidade **instalada** B100 por unidade, 2025 (não necessariamente autorizada na data atual). Tabela 4.11 produção por UF 2016–2025. URL do CSV direto A VERIFICAR (links não recuperados).
- GET sem parâmetros/corpo; ZIP, conteúdo e encoding A VERIFICAR, sem autenticação aparente, limite não publicado. Frequência aparentemente mensal para painel, defasagem e competência máximas A VERIFICAR; anuário anual, referência 2025, publicado agosto/2026. Licença portal CC BY-ND 3.0 (https://creativecommons.org/licenses/by-nd/3.0/); escopo dos dados/redistribuição derivada A VERIFICAR.
- Layout: cabeçalho novo A VERIFICAR, não assumir o antigo. Amostra artificial de campos semânticos, não nomes físicos: `unidade produtora;UF;capacidade instalada\nUNIDADE FICTÍCIA;MT;100`; unidade de medida A VERIFICAR. Preservar separação capacidade autorizada/instalada/produção; excluir nomes pessoais.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

**APROVADA e IMPLEMENTADA.** Os ZIPs novos respondem 200 com dados até **10/2026** e substituem os CSVs parados em 08/2023: `pb-da-etanol.zip` (998 KB) e `pb-da-biodiesel.zip` (114 KB). Colunas: Mês/Ano, Razão Social, CNPJ, Região, Estado, Município e capacidade (m³/d); CSV com vírgula e decimal brasileiro. Em 10/2026, MT tinha 28 plantas de etanol (24.848 m³/d de anidro e 31.263 m³/d de hidratado) e 17 de biodiesel (10.770 m³/d). Implementado em `src/nivon/fontes/anp_biocombustiveis.py`: soma por UF e planta a planta em MT, base do cadastro de usinas. Capacidade autorizada ≠ produção.

## Decisão do Bruno (07/12/2026)

Licença CC BY-ND 3.0: o Bruno aceitou seguir com o uso dos dados da ANP no NIVON, inclusive em produto. Manter a atribuição "Fonte: ANP" em todo relatório.
