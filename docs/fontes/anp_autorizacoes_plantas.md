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
