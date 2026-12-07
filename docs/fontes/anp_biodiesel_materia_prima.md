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
