# OFAC — listas de sanções (I4)
## Fonte, endpoints
https://ofac.treasury.gov/sanctions-list-service ; portal https://sanctionslist.ofac.treas.gov/ ; FAQ https://ofac.treasury.gov/faqs/topic/1641 ; hashes oficiais https://ofac.treasury.gov/specially-designated-nationals-list-sdn-list/hash-values-for-ofac-sanctions-list-files . Abertura da página 07/12/2026 bem-sucedida na ferramenta (HTTP A VERIFICAR). Candidato de download https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV tentado, sem corpo; confirmar URL a partir do SLS, não usar como homologada.
## Dados e revisão
SDN e Non-SDN Consolidadas, XML/CSV, UID e programas, embarcações/empresas e medidas aplicáveis. Frequência por mudança, delta disponível conforme FAQ. Histórico de snapshots e ações https://ofac.treasury.gov/recent-actions ; início do arquivo histórico completo A VERIFICAR; não tratar lista atual como lista válida em datas anteriores. Comparar UID, tipo de lista, ação e data efetiva; verificar hash.
## Amostra e termos
3–5 linhas reais não reproduzidas: listas incluem pessoas naturais, e o download não foi recuperado. Restringir NIVON a entidades PJ/embarcações relevantes com atributos mínimos, sem dados pessoais. Termos não encontrados para redistribuição específica dos arquivos; atribuir OFAC, preservar link/data. Sem cobrança anunciada; termos, cotas e automação A VERIFICAR.
## NIVON
Não localizado adaptador dedicado OFAC. Pergunta: fornecedor de fertilizantes ou navio está sujeito a medida publicada? Sinal para revisão humana; homônimos não são confirmação, sanções dependem de programa/jurisdição/vigência e não substituem decisão jurídica. Classificação restrita até validação de dados/licença; P2.

## Controle
Pesquisa 07/12/2026. HTTP numérico A VERIFICAR: ferramenta web não expõe status bruto; acesso direto indisponível por DNS. Não tratar falha local como HTTP 403 da fonte. Verificar licença específica, tamanho, paginação, limites, versão e conteúdo antes de implementar; não contornar login, não incluir dados pessoais, não armazenar credenciais no GitHub. Nenhuma operação executada em GCP.

## Homologação (Claude, 07/12/2026)

**APROVADA (P2).** `SDN.CSV` responde 200. Uso para checagem de contraparte, não como série analítica. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
