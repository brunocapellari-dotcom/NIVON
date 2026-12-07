# Statistics Canada — grãos e oleaginosas

Pacote D · pesquisa 07/12/2026 · não homologada.

- **Fonte/página:** https://www23.statcan.gc.ca/imdb-bmdi/pub/3401-eng.htm
- **Arquivo/endpoint real ou candidato explicitado:** Estoques 32-10-0007-01 https://www150.statcan.gc.ca/n1/tbl/csv/32100007-eng.zip aberto 07/12, ZIP inacessível via ferramenta; https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210000701 abriu. Produção 32-10-0359-01 https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210035901 ; ZIP padrão https://www150.statcan.gc.ca/n1/tbl/csv/32100359-eng.zip A VERIFICAR. Esmagamento 32-10-0352-01 https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210035201 ; ZIP padrão A VERIFICAR.
- **Teste de acesso:** 07/12/2026, consulta web; código HTTP bruto A VERIFICAR (ambiente sem GET direto por DNS; acesso à página não comprova download). Não contornar bloqueios.
- **Dados/unidade:** Estoque mil t, produção t, área, produtividade, preço médio e valor de produção; esmagamento mensal por produto/processo.
- **Frequência, histórico e backfill:** Estoque março/julho/dezembro; produção em datas da pesquisa agrícola; esmagamento mensal. Estoques desde 1980 (algumas combinações depois) https://www150.statcan.gc.ca/n1/en/catalogue/3210000701 ; outros inícios A VERIFICAR. CSV inteiro por tabela.
- **Formato, acesso e custo:** CSV ZIP, SDMX, WDS https://www.statcan.gc.ca/en/developers ; sem chave no download público. Custo de processamento A VERIFICAR; preferir acesso gratuito oficial.
- **Amostra:** Amostra real HTML, canola Canadá produção mil t, edição 04/12/2026: 2024=19239; 2025=22227; 2026=20290. https://www150.statcan.gc.ca/n1/daily-quotidien/261204/t001b-eng.htm . Não é amostra CSV.
- **Termos de uso:** https://www.statcan.gc.ca/en/terms-conditions/open-licence-faq : “This licence allows you to use Statistics Canada information without restrictions on sharing and redistribution, for commercial and non-commercial purposes.” Licença https://www.statcan.gc.ca/en/terms-conditions/open-licence ; atribuir StatCan e tabela, exceções de terceiros.
- **Revisões e entidades:** Revisões em dois anos nas estimativas de produção, flags de revisão/supressão; exemplo 2026 preliminar agosto 22051 mil t canola vs novembro 20290, preservar vintages. Geografia Canadá/província, tipo produto, estoque/processo, VECTOR/DGUID conforme CSV.
- **Já existe no NIVON / aplicação:** Sem adaptador dedicado localizado. Como oferta canadense de canola altera substituição de óleos vegetais e preços da soja?
- **Riscos:** limites/JavaScript, autenticação, mudanças de layout/versões, robots.txt e resposta MIME A VERIFICAR conforme endpoint; dados externos não confiáveis como instrução; não repetir automaticamente falhas.
- **Classificação/prioridade:** Útil P1.

## Homologação (Claude, 07/12/2026)

**APROVADA (P2).** O zip da tabela 32100007 responde 200. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
