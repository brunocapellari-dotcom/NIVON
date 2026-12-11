# Ficha de fonte: IBGE — LSPA SIDRA 6588

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://www.ibge.gov.br/estatisticas/economicas/agricultura-e-pecuaria/9201-levantamento-sistematico-da-producao-agricola.html
- **Arquivo/endpoint real:** https://apisidra.ibge.gov.br/values/t/6588/n3/51/v/all/p/last%201/c48/all ; https://servicodados.ibge.gov.br/api/v3/agregados/6588/metadados ; https://sidra.ibge.gov.br/tabela/6588 (todos tentados, não acessíveis aqui). Claude registrou HTTP 200 em 07/12 no roadmap 7.7; não é nosso teste.
- **O que mede (séries) e unidade:** Estimativa anual atualizada mensalmente de área plantada/colhida (ha), produção (t conforme produto), rendimento (kg/ha conforme produto). Não é produção mensal. Código de cada variável e produto deve ser obtido no metadado oficial; A VERIFICAR: não copiar IDs de agregadores. Classificação c48 é hipótese de consulta a confirmar. Soja, milho total, 1ª e 2ª safras, algodão, trigo, arroz, sorgo e feijão são o recorte.
- **Frequência e horário de divulgação:** Mensal, calendário IBGE; hora A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** LSPA desde 1972, início da série 6588 A VERIFICAR. Solicitar períodos por UF, produto e variável; guardar edições mensais, não apenas estimativa final.
- **Formato e acesso:** SIDRA JSON, API Agregados metadados; publicações mensais no FTP; sem chave conhecida.
- **Exemplo de campos:** Exemplo oficial de estimativa nacional outubro/2026 (t, não retorno da API): soja 174.987.245; milho 1ª safra 29.690.217; algodão herbáceo 9.495.531. Fonte: https://ftp.ibge.gov.br/Producao_Agricola/Levantamento_Sistematico_da_Producao_Agricola_%5Bmensal%5D/Fasciculo_Indicadores_IBGE/2026/estProdAgri_202610.pdf#page=31 (texto indexado; conferir tabela na homologação).
- **Termos de uso:** Termos de uso comercial, redistribuição de bases e atribuição específicos: termos não encontrados em https://www.ibge.gov.br/acesso-informacao/acoes-e-programas/politica-de-privacidade.html . A licença da Agência de Notícias (não da API) diz literalmente “É permitida a reprodução do conteúdo desde que citada a fonte.” https://agenciadenoticias.ibge.gov.br/agencia-sala-de-imprensa/2080-agencia-de-noticias/an-artigos-diversos/9277-licenca.html . Não estender automaticamente aos datasets; atribuir IBGE e validar.
- **Revisões:** Revisão mensal da estimativa; chave ano-safra/calendário × mês de divulgação × UF × produto × variável, guardar vintage e erro contra final.
- **Entidades:** Código UF 51 para MT; geografia e códigos de classificação lidos do metadado.
- **Já existe no NIVON?:** coletores_agro_ibge_wdi.py e agrobr_setoriais.py já têm PAM, não LSPA 6588; não duplicar PAM.
- **Uso no NIVON:** Conab e IBGE divergem sobre a safra de MT? Comparar mesma cultura e período, sem fundir metodologias.
- **Classificação e prioridade:** Útil P0, códigos e resposta direta pendentes.
- **Riscos:** Em 07/12/2026, a ferramenta de pesquisa não expôs HTTP bruto e o ambiente de acesso direto falhou em DNS; não inventar 200/403. Robots.txt, limites de requisição, Cloudflare e eventual login A VERIFICAR no endpoint específico. Não contornar. Dados públicos sem cobrança de consulta anunciada; custo de processamento A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**APROVADA (P0).** A tabela SIDRA 6588 responde com dados de MT. Respeitar a vintage: cada mês reestima a safra, então gravar `data_publicacao` e não sobrescrever a estimativa anterior. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
