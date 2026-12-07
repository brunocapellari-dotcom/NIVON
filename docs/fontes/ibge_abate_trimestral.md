# Ficha de fonte: IBGE — abate trimestral

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://www.ibge.gov.br/estatisticas/economicas/agricultura-e-pecuaria/9203-pesquisas-trimestrais-do-abate-de-animais.html
- **Arquivo/endpoint real:** https://apisidra.ibge.gov.br/values/t/1092/n3/51/v/all/p/last%201 (tentado, inacessível); https://apisidra.ibge.gov.br/values/t/1093/n3/51/v/all/p/last%201 e https://apisidra.ibge.gov.br/values/t/1094/n3/51/v/all/p/last%201 (consultas candidatas não testadas; validar classificação). IDs 1092/1093/1094 confirmados pelo Anuário IBGE https://anuario.ibge.gov.br/images/aeb/2024/s3/2_pdf/s3t4101.pdf#page=1 .
- **O que mede (séries) e unidade:** Cabeças abatidas e peso total de carcaças em kg, bovinos, suínos e frangos sob inspeção. Não cobre abate informal e não mede efetivo.
- **Frequência e horário de divulgação:** Trimestral, primeiros resultados Brasil cerca de um mês antes dos completos UF; exemplo 2T2026 completos 15/09/2026.
- **Histórico disponível (desde quando) e como baixar o histórico:** Pesquisa trimestral desde 1997; validar período de cada tabela. Solicitar todas as variáveis e períodos por UF em lotes.
- **Formato e acesso:** SIDRA JSON; arquivos XLSX de publicação; sem chave anunciada.
- **Exemplo de campos:** Dados reais do Anuário (Brasil, cabeças bovinas, coluna total, meses 2023): setembro 2.887.190; outubro 3.067.025; novembro 3.048.056. Fonte Anuário acima; não são linhas da API.
- **Termos de uso:** Termos de uso comercial, redistribuição de bases e atribuição específicos: termos não encontrados em https://www.ibge.gov.br/acesso-informacao/acoes-e-programas/politica-de-privacidade.html . A licença da Agência de Notícias (não da API) diz literalmente “É permitida a reprodução do conteúdo desde que citada a fonte.” https://agenciadenoticias.ibge.gov.br/agencia-sala-de-imprensa/2080-agencia-de-noticias/an-artigos-diversos/9277-licenca.html . Não estender automaticamente aos datasets; atribuir IBGE e validar.
- **Revisões:** Revisões e erratas documentadas (1094, frangos 2008–2022); preservar publicação preliminar/completa, data, referência e hash.
- **Entidades:** UF e espécie/categoria, não município por estabelecimento.
- **Já existe no NIVON?:** EXISTENTE parcial: src/nivon/agrobr_setoriais.py, contrato abate_trimestral (bovino/suino/frango, cabeças e carcaça kg); fora do job. Reaproveitar contrato, coletar evidência primária sem novo motor.
- **Uso no NIVON:** Qual dinâmica pecuária de MT e possível demanda alimentar? Abate não permite estimar sozinho consumo de ração.
- **Classificação e prioridade:** Útil P0, REAPROVEITAR.
- **Riscos:** Em 07/12/2026, a ferramenta de pesquisa não expôs HTTP bruto e o ambiente de acesso direto falhou em DNS; não inventar 200/403. Robots.txt, limites de requisição, Cloudflare e eventual login A VERIFICAR no endpoint específico. Não contornar. Dados públicos sem cobrança de consulta anunciada; custo de processamento A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**FORA DO ESCOPO.** A diretriz mestra de 07/12/2026 removeu a pecuária do NIVON. A ficha é preservada como registro e não deve ser implementada. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
