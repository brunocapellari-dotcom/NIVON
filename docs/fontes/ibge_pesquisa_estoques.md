# Ficha de fonte: IBGE — Pesquisa de Estoques

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://www.ibge.gov.br/estatisticas/economicas/agricultura-e-pecuaria/9199-pesquisa-de-estoques.html
- **Arquivo/endpoint real:** https://apisidra.ibge.gov.br/values/t/255/n3/51/v/all/p/last%201 (tentado, inacessível; contrato SIDRA a verificar); https://ftp.ibge.gov.br/Estoque/Pesquisa_de_Estoques_%5Bsemestral%5D/Tabelas/estoque_202502_3.xls (link real do índice FTP, aberto sem sucesso); https://ftp.ibge.gov.br/Estoque/Pesquisa_de_Estoques_%5Bsemestral%5D/Tabelas/estoque_202601_4.xls (listado no índice).
- **O que mede (séries) e unidade:** Quantidade estocada por produto em t, capacidade útil por tipo em t ou m³ e número de estabelecimentos. Universo a partir de 2.000 m³ ou 1.200 t; não equivale a todo armazenamento na fazenda.
- **Frequência e horário de divulgação:** Semestral, posições 30/06 e 31/12; publicação 13/11/2026 para 1S2026 e 11/06/2026 para 2S2025; horário exato API A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Pesquisa atual desde 2S1987, índice FTP acessível lista 2S2017 a 1S2026. SIDRA 255 candidato para estoques; número das tabelas SIDRA de capacidade por tipo e início exato A VERIFICAR (portal não acessível); tabelas XLS 1 estabelecimentos, 2 propriedade, 3 atividade, 4 produtos são números da publicação, não IDs SIDRA.
- **Formato e acesso:** SIDRA JSON e FTP XLS, sem chave indicada; usar recorte UF/município conforme nível disponível.
- **Exemplo de campos:** Três valores reais de publicação oficial de 2S2025 (Brasil, estoque em milhões t, arredondados): milho 22,8; soja 7,3; trigo 6,0. https://agenciadenoticias.ibge.gov.br/agencia-sala-de-imprensa/2013-agencia-de-noticias/releases/47075-capacidade-de-armazenagem-agricola-cresce-1-1-e-chega-a-233-8-milhoes-de-toneladas-no-segundo-semestre-de-2025 . Não são linhas da API.
- **Termos de uso:** Termos de uso comercial, redistribuição de bases e atribuição específicos: termos não encontrados em https://www.ibge.gov.br/acesso-informacao/acoes-e-programas/politica-de-privacidade.html . A licença da Agência de Notícias (não da API) diz literalmente “É permitida a reprodução do conteúdo desde que citada a fonte.” https://agenciadenoticias.ibge.gov.br/agencia-sala-de-imprensa/2080-agencia-de-noticias/an-artigos-diversos/9277-licenca.html . Não estender automaticamente aos datasets; atribuir IBGE e validar.
- **Revisões:** Revisões expressamente documentadas, inclusive correção de tabela 3 de 2017; preservar edição, data de publicação, competência, SHA.
- **Entidades:** UF, município, região; códigos SIDRA/IBGE; suprimidos não são zero.
- **Já existe no NIVON?:** Não localizado adaptador específico. coletores_agro_ibge_wdi.py é padrão reaproveitável; SICARM complementar.
- **Uso no NIVON:** Quanto estoque havia no fim do semestre e qual capacidade estrutural de MT? Não subtrair t de m³ nem extrapolar ocupação atual.
- **Classificação e prioridade:** Útil P0, IDs e teste direto pendentes.
- **Riscos:** Em 07/12/2026, a ferramenta de pesquisa não expôs HTTP bruto e o ambiente de acesso direto falhou em DNS; não inventar 200/403. Robots.txt, limites de requisição, Cloudflare e eventual login A VERIFICAR no endpoint específico. Não contornar. Dados públicos sem cobrança de consulta anunciada; custo de processamento A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**APROVADA (P0), corrigida.** A SIDRA 255 tem nível N6 (**municipal**), semestral de 200702 a 202601; MT tinha 23.145.799 t no 1º sem/2026. Complementar com a **SIDRA 259** (capacidade útil por município), que substitui o SICARM. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
