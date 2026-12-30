# Câmara e Senado — tramitação legislativa (I2)
## Fonte, endpoints
Câmara: https://dadosabertos.camara.leg.br/swagger/api.html ; arquivo anual documentado: https://dadosabertos.camara.leg.br/arquivos/proposicoes/csv/proposicoes-2026.csv ; tema: https://dadosabertos.camara.leg.br/api/v2/referencias/proposicoes/codTema . Ambos tentados em 07/12/2026 sem corpo recuperado.
Senado: https://www12.senado.leg.br/dados-abertos/legislativo/projetos-e-materias/pesquisa-materias ; Swagger https://legis.senado.leg.br/dadosabertos/api-docs/swagger-ui/index.html abriu interface sem corpo legível. Endpoint JSON específico do Senado A VERIFICAR no OpenAPI; não presumir path legado.
## Dados, história, frequência
Câmara: proposições e temas por ano, atualização diária documentada. Consultar catálogo codTema, resolver ID dos temas Agricultura, Pecuária, Abastecimento, comércio/transportes e Meio Ambiente conforme denominação atual; baixar proposiçõesTemas-{ano}.csv pelo caminho documentado; join por ID, deduplicar múltiplos temas. Senado: pesquisa básica, assuntos de matéria e pesquisa por período de apresentação de até um ano; consultar tramitação. Histórico inicial por API/arquivo A VERIFICAR.
## Formato, amostra, termos
CSV/XLSX/JSON/XML na Câmara; API REST/Swagger Senado. Sem cobrança anunciada. 3–5 linhas reais A VERIFICAR; não usar nomes de autores, campos pessoais ou dados de parlamentares. Campos conceituais: id/URI, tipo, número, ano, ementa, tema, tramitação, data, situação. Termos específicos de dados comerciais/redistribuição e atribuição não encontrados nesta pesquisa; atribuir cada Casa, indicar link e data. Preservar estados de tramitação, versões e vínculo entre proposições, sem contar projeto como norma vigente.
## NIVON
Não localizado adaptador dedicado. Pergunta: quais propostas sobre armazenagem, fertilizantes, crédito e transporte tiveram avanço legislativo? Classificação útil condicional; P2.

## Controle
Pesquisa 07/12/2026. HTTP numérico A VERIFICAR: ferramenta web não expõe status bruto; acesso direto indisponível por DNS. Não tratar falha local como HTTP 403 da fonte. Verificar licença específica, tamanho, paginação, limites, versão e conteúdo antes de implementar; não contornar login, não incluir dados pessoais, não armazenar credenciais no GitHub. Nenhuma operação executada em GCP.

## Homologação (Claude, 07/12/2026)

**APROVADA (P2).** `proposicoes-2026.csv` da Câmara responde 200 (363 linhas na amostra); a documentação do Senado responde 200. Uso apenas como sinal qualitativo de legislação. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
