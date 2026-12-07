# Federal Register — atos regulatórios dos EUA (I3)
## Fonte e acesso
NARA/OFR, catálogo https://catalog.data.gov/dataset/federalregister-gov-and-api ; documentação oficial https://www.federalregister.gov/developers/documentation/api/v1 abriu HTML em 07/12/2026. Consulta de exemplo oficial tentada: https://www.federalregister.gov/api/v1/documents.json?per_page=3&conditions%5Bterm%5D=soybeans ; corpo não recuperado. Parâmetros efetivos e paginação validar no OpenAPI.
## Dados, frequência, história
Documentos publicados (regras, propostas, notices, atos presidenciais), identificador, título, data, agência, abstract e link PDF. Diário em dias de publicação; série digital pesquisável desde 1994 indicada na documentação a confirmar no retorno. Filtrar termos soybean, corn, fertilizer, tariff, HTS, agencies USDA/USTR/Commerce/Treasury quando códigos resolvidos pela API; não depender de keyword isolada. Vincular data efetiva, exceção, revisão e HTS. Public inspection não é ato final.
## Formato, amostra, licença
JSON/CSV, consulta pública sem cobrança anunciada; limites e chave A VERIFICAR. 3–5 linhas reais A VERIFICAR. “termos não encontrados” quanto a licença específica de redistribuição dos campos, ressalvar anexos de terceiros; atribuir OFR/NARA e documento. Confirmar texto juridicamente relevante no PDF oficial GovInfo, não no resumo eletrônico. Não usar logotipo nem simular fonte oficial.
## NIVON
Não localizado adaptador dedicado. Pergunta: quais medidas comerciais dos EUA alcançam códigos de produtos de interesse do MT e quando entram em vigor? Classificação útil condicional; P2.

## Controle
Pesquisa 07/12/2026. HTTP numérico A VERIFICAR: ferramenta web não expõe status bruto; acesso direto indisponível por DNS. Não tratar falha local como HTTP 403 da fonte. Verificar licença específica, tamanho, paginação, limites, versão e conteúdo antes de implementar; não contornar login, não incluir dados pessoais, não armazenar credenciais no GitHub. Nenhuma operação executada em GCP.

## Homologação (Claude, 07/12/2026)

**APROVADA (P2).** A API JSON responde 200 (3.175 documentos para "soybeans"). Domínio público dos EUA. Uso como sinal qualitativo. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
