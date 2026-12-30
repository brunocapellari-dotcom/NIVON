# IBAMA — termos de embargo (I6b)
## Fonte, arquivos
https://dadosabertos.ibama.gov.br/dataset/fiscalizacao-termo-de-embargo ; catálogo lido em 07/12/2026, versão 2.0, metadados atualizados 25/11/2026.
- Termos CSV: https://stibamadadosabertosprd.blob.core.windows.net/dados-abertos/dados/TERMOS_DE_EMBARGO/TERMO_EMBARGO/termo_de_embargo.csv
- Histórico CSV: https://stibamadadosabertosprd.blob.core.windows.net/dados-abertos/dados/TERMOS_DE_EMBARGO/TERMO_EMBARGO_HISTORICO/termo_embargo_historico.csv
- Dicionário: https://dadosabertos.ibama.gov.br/pt_BR/dataset/4b292c2e-56bb-4639-9ea2-a9b02fea9558/resource/e1c3e36b-80f4-45e2-842c-d43fdde23265/download/metadados_termo-de-embargo.csv
Todos os links de recurso foram clicados, sem CSV recuperado. HTTP A VERIFICAR.
## Dados, frequência, história
Termo, situação, localização, polígono/ponto, data de lavratura e alterações; diário conforme catálogo, cobertura de todos os termos registrados no sistema, data inicial A VERIFICAR. Metadados de atualização não são data de atualização de conteúdo. CSV/XML/JSON, consulta sem cobrança anunciada.
## Amostra, termos e revisão
3–5 linhas reais não incluídas: CSV inacessível e pode conter informações pessoais. Usar só atributos estritamente necessários sem CPF/nome pessoal/e-mail/endereço; eventual geometria sensível requer revisão. Catálogo indica literalmente “Outra (Aberta)”; condições comerciais, redistribuição e atribuição detalhadas A VERIFICAR. Atribuir IBAMA. Preservar histórico de alteração, levantamento/suspensão do embargo e vigência; não rotular todo município ou empresa por coincidência de nome.
## NIVON
Não localizado adaptador específico. Pergunta: há interseção entre polígono de embargo vigente e área autorizada de análise? Sinal para diligência, não prova isolada de origem de soja, ilegalidade de cadeia ou conformidade com EUDR/moratória. Classificação útil condicional à minimização/licença; P2.

## Controle
Pesquisa 07/12/2026. HTTP numérico A VERIFICAR: ferramenta web não expõe status bruto; acesso direto indisponível por DNS. Não tratar falha local como HTTP 403 da fonte. Verificar licença específica, tamanho, paginação, limites, versão e conteúdo antes de implementar; não contornar login, não incluir dados pessoais, não armazenar credenciais no GitHub. Nenhuma operação executada em GCP.

## Homologação (Claude, 07/12/2026)

**APROVADA (P1), dado pessoal.** `termo_de_embargo.csv` responde 200 e contém nome e CPF/CNPJ de pessoas físicas. Classificar como RESTRICTED. No NIVON, só agregados por município/área; nunca publicar nome ou CPF nem versionar amostra. Atenção: há datas inválidas na fonte (ex.: ano 2925), então validar `DAT_EMBARGO`. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
