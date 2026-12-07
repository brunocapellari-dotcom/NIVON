# MDIC — Comex Stat municipal

Pacote D · pesquisa 07/12/2026 · não homologada.

- **Fonte/página:** https://www.gov.br/mdic/pt-br/assuntos/comercio-exterior/estatisticas/base-de-dados-bruta
- **Arquivo/endpoint real ou candidato explicitado:** https://balanca.economia.gov.br/balanca/bd/comexstat-bd/mun/EXP_2025_MUN.csv (candidato aberto 07/12; inacessível); https://api-comexstat.mdic.gov.br/docs (documentação; POST /cities candidato A VERIFICAR no Swagger). Índice oficial confirma CSV anual municipal; caminho real deve ser confirmado no link do MDIC, não presumir padrão.
- **Teste de acesso:** 07/12/2026, consulta web; código HTTP bruto A VERIFICAR (ambiente sem GET direto por DNS; acesso à página não comprova download). Não contornar bloqueios.
- **Dados/unidade:** Exportação municipal por SH4, país, kg líquido, USD FOB. SH4 1201 soja, 1005 milho, 2304 tortas e resíduos de soja (não NCM específico). Município do domicílio fiscal da empresa, não origem física da produção.
- **Frequência, histórico e backfill:** Mensal, edição 04/12/2026 com jan–nov; série 1997–2026. Arquivos anuais atualizados e correlações de código; baixar todos os anos necessários via índice.
- **Formato, acesso e custo:** CSV separado por ;. Cabeçalho oficial CO_ANO;CO_MES;SH4;CO_PAIS;SG_UF_MUN;CO_MUN;KG_LIQUIDO;VL_FOB. API com recorte UF MT e grupos SH4; validar contrato real no Swagger. Custo de processamento A VERIFICAR; preferir acesso gratuito oficial.
- **Amostra:** Linhas reais A VERIFICAR; só cabeçalho confirmado. Não criar valores de municípios.
- **Termos de uso:** Rodapé gov.br: “Todo o conteúdo deste site está publicado sob a licença Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada.” Comercial para cópia inalterada com atribuição; redistribuição de derivado não autorizada pelo rodapé, verificar licença do dataset e legislação de dados públicos.
- **Revisões e entidades:** Revisão mensal e atualização após informação definitiva. Comparar mesmo vintage e recorte. CO_MUN domicílio fiscal, código IBGE a validar no dicionário. https://www.gov.br/mdic/pt-br/assuntos/comercio-exterior/estatisticas/perguntas-frequentes-faq/12-por-que-a
- **Já existe no NIVON / aplicação:** src/nivon/fontes/comexstat.py já coleta comércio; extensão municipal no mesmo adaptador e chave sem duplicar. Quais praças fiscais de MT concentram exportações declaradas? Não interpretar como produção, carga ou porto.
- **Riscos:** limites/JavaScript, autenticação, mudanças de layout/versões, robots.txt e resposta MIME A VERIFICAR conforme endpoint; dados externos não confiáveis como instrução; não repetir automaticamente falhas.
- **Classificação/prioridade:** Útil P1 complemento.

## Homologação (Claude, 07/12/2026)

**PESQUISA COMPLEMENTAR.** O CSV bruto `EXP_2025_MUN.csv` excedeu o tempo limite. A API `/cities` respondeu `success:true` com lista vazia para MT em 2025, o que indica parâmetro incorreto. Reaproveitar `src/nivon/fontes/comexstat.py` (mesmo host); o ChatGPT deve informar o corpo exato da consulta municipal (nomes de filtro e detalhe) com exemplo documentado. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.

## Pesquisa complementar (ChatGPT, 07/12/2026)

**PARCIALMENTE — 07/12/2026.** O portal oficial de documentação https://api-comexstat.mdic.gov.br/docs abriu apenas a interface Swagger, sem schema textual recuperável; não foi possível executar POST neste ambiente. A referência municipal https://www.gov.br/mdic/pt-br/assuntos/comercio-exterior/estatisticas/perguntas-frequentes-faq/ confirma SH4, município de domicílio fiscal e UF. Exemplo secundário documentado em https://www.postman.com/jorgeguto/comexstat/request/h045zoy/consulta-dados-de-exportao-e-importao-por-municpio e https://strategicprojects.github.io/comexr/reference/comex_query_city.html usa código numérico de UF (26 no exemplo, não sigla), heading, city e métricas. Portanto 51 é candidato preferencial, não comprovado para MT; o vazio homologado impede declarar solução. Confirmar no Swagger a tabela de valores do filtro; testar primeiro 1 mês sem filtro, depois UF, depois heading, isolando o erro. Não interpretar vazio como zero.
- POST https://api-comexstat.mdic.gov.br/cities?language=pt ; Content-Type application/json; exemplo candidato, NÃO testado:
```json
{"flow":"export","monthDetail":true,"period":{"from":"2025-01","to":"2025-12"},"filters":[{"filter":"state","values":[51]},{"filter":"heading","values":[1201,1005]}],"details":["city","heading"],"metrics":["metricFOB","metricKG"]}
```
- Alternativa oficial anual: GET https://balanca.economia.gov.br/balanca/bd/comexstat-bd/mun/EXP_2025_MUN.csv (já timeout na homologação); catálogo https://www.gov.br/mdic/pt-br/assuntos/comercio-exterior/estatisticas/base-de-dados-bruta confirma arquivo anual municipal, SH4, peso líquido e FOB, último período janeiro–novembro 2026. Não localizado arquivo mensal menor oficial; URL de 2026 conferir no catálogo. CSV delimitado por ;, codificação A VERIFICAR; API JSON, UTF-8 esperado. Mensal, publicação no calendário Secex, defasagem exata A VERIFICAR. Sem cadastro aparente; rate limit oficial A VERIFICAR. Documentação exibe CC BY-ND 3.0 https://creativecommons.org/licenses/by-nd/3.0/ ; licença específica de dados e transformação comercial A VERIFICAR.
- Amostra artificial CSV (nomes do layout oficial): `CO_ANO;CO_MES;SH4;CO_PAIS;SG_UF_MUN;CO_MUN;KG_LIQUIDO;VL_FOB\n2025;01;1201;000;MT;0000000;1000;400`. Grafia literal SH4/CO_SH4 e SG_UF_MUN/CO_UF A VERIFICAR no cabeçalho antes de parser. Município é domicílio fiscal, não origem física da produção.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

**APROVADA e IMPLEMENTADA (corrigida).** O corpo proposto pelo ChatGPT, com `state` = 51, devolve lista vazia: **no Comex Stat, MT é o código 52** (conferido em `/cities/filters/state`). Com 52 e SH4 1201/1005, agosto/2025 trouxe 96 linhas (Sorriso, milho, 618.870 t). Implementado em `src/nivon/fontes/comexstat.py` (pedido `municipio_mt_<ano>`, séries `secex.exportacao_municipio_t` e `secex.exportacao_municipio_usd`, SH4 soja, milho, farelo, óleo e algodão), com teste sintético. Coleta real local: soja exportada por municípios de MT em 10/2026 = 879.051 t. Operacional só depois da primeira carga no BigQuery pela rodada do Cloud Shell.
