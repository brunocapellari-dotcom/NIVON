# Ficha de fonte: IBGE — API Localidades

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://servicodados.ibge.gov.br/api/docs/localidades
- **Arquivo/endpoint real:** https://servicodados.ibge.gov.br/api/v1/localidades/estados/51/municipios (tentado, inacessível); https://www.ibge.gov.br/explica/codigos-dos-municipios.php (índice oficial, retorno da abertura indisponível). Claude registrou API 200 em 07/12, roadmap 7.3.
- **O que mede (séries) e unidade:** Identificador municipal de 7 dígitos, nome, UF e hierarquia territorial; campos JSON conhecidos id/nome, objetos microrregião e região imediata/intermediária conforme versão, verificar resposta.
- **Frequência e horário de divulgação:** Atualização quando há alteração territorial/cadastral; horário A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Snapshot atual, não série temporal pronta. Arquivar vintages, consultar Divisão Territorial Brasileira do IBGE para histórico; início A VERIFICAR.
- **Formato e acesso:** API JSON v1 sem chave conhecida; documentação acima.
- **Exemplo de campos:** Exemplo real de mudança: Boa Esperança do Norte 5101837, instalado 01/01/2025 (https://www.ibge.gov.br/cidades-e-estados/mt/boa-esperanca-do-norte.html). Sorriso 5107925 consta no config/fontes.yaml e precisa conferir API. Demais linhas JSON A VERIFICAR.
- **Termos de uso:** Termos de uso comercial, redistribuição de bases e atribuição específicos: termos não encontrados em https://www.ibge.gov.br/acesso-informacao/acoes-e-programas/politica-de-privacidade.html . A licença da Agência de Notícias (não da API) diz literalmente “É permitida a reprodução do conteúdo desde que citada a fonte.” https://agenciadenoticias.ibge.gov.br/agencia-sala-de-imprensa/2080-agencia-de-noticias/an-artigos-diversos/9277-licenca.html . Não estender automaticamente aos datasets; atribuir IBGE e validar.
- **Revisões:** IBGE atualiza por criação, fusão, desmembramento e alteração de nomes. Usar SCD2 valid_from/valid_to; não reatribuir histórico de municípios de origem para Boa Esperança sem regra espacial.
- **Entidades:** id como string de 7 dígitos; UF primeiros dois; aliases nome/UF; evitar identificação apenas por texto.
- **Já existe no NIVON?:** Sem cadastro mestre localizado; código IBGE já usado em conab_dados.py e ant t MDF-e; não reimplementar tabela de aliases desconectada.
- **Uso no NIVON:** Chave canônica de municípios para cruzar frete, safra, usinas, armazéns e comércio.
- **Classificação e prioridade:** Útil P0; primeiro gate do cadastro.
- **Riscos:** Em 07/12/2026, a ferramenta de pesquisa não expôs HTTP bruto e o ambiente de acesso direto falhou em DNS; não inventar 200/403. Robots.txt, limites de requisição, Cloudflare e eventual login A VERIFICAR no endpoint específico. Não contornar. Dados públicos sem cobrança de consulta anunciada; custo de processamento A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**APROVADA (P0), base do cadastro mestre.** A API responde 200 com 142 municípios de MT, incluindo 5101837 Boa Esperança do Norte. Chave canônica: código IBGE de 7 dígitos. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
