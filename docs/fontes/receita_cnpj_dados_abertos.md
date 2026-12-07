# Ficha de fonte: Receita Federal — CNPJ PJ

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/dados-abertos/cadastros
- **Arquivo/endpoint real:** https://arquivos.receitafederal.gov.br/dados/cnpj/dados_abertos_cnpj/ (diretório oficial citado em publicação do CADE, tentado e inacessível); https://www.gov.br/receitafederal/dados/cnpj-metadados.pdf/view (layout oficial). Arquivos de empresas/estabelecimentos por competência, nomes e tamanhos atuais A VERIFICAR.
- **O que mede (séries) e unidade:** Cadastro PJ: CNPJ básico/ordem/DV, natureza jurídica, CNAE principal/secundário, município, UF, situação cadastral e data. Não atividade real nem capacidade.
- **Frequência e horário de divulgação:** Mensal conforme catálogo a confirmar; hora A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Snapshots por mês; período mantido no diretório A VERIFICAR; baixar apenas competência necessária e dicionários de CNAE/municípios/situação.
- **Formato e acesso:** ZIP/CSV delimitado por ponto e vírgula; layout oficial dezembro/2021, verificar atual e mudança CNPJ alfanumérico. Diretório não lido; tamanho não confirmado. Não baixar Sócios.
- **Exemplo de campos:** Linhas reais não obtidas, A VERIFICAR. Cabeçalho lógico (não cabeçalho CSV): CNPJ BÁSICO; CNPJ ORDEM; CNPJ DV; IDENTIFICADOR MATRIZ/FILIAL; CNAE FISCAL PRINCIPAL; MUNICÍPIO; SITUAÇÃO CADASTRAL.
- **Termos de uso:** Rodapé gov.br: “Todo o conteúdo deste site está publicado sob a licença Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada.” Atribuição requerida; uso comercial de cópia inalterada possível segundo CC BY-ND, redistribuição de derivado não autorizada pela licença. Confirmar aplicação ao dataset. https://creativecommons.org/licenses/by-nd/3.0/deed.pt-br . Para sigilo e limites: https://www.gov.br/receitafederal/dados/nota_cocad_no_47_2024.pdf ; termos específicos de reutilização comercial e redistribuição derivados A VERIFICAR.
- **Revisões:** Alterações cadastrais, situação, CNAE; guardar mês e hash, vigência e diferença entre snapshots.
- **Entidades:** CNPJ estabelecimento como texto; município RFB precisa de tabela de equivalência IBGE, não assumir mesmo código. Filtrar somente PJ, excluir pessoa física, MEI/empresário individual se identificação de pessoa for inevitável; sem nomes de sócios, telefone, e-mail, endereço residencial.
- **Já existe no NIVON?:** Não localizado adaptador dedicado nem cadastro mestre.
- **Uso no NIVON:** Identificar estabelecimentos industriais PJ e sua atividade declarada; confirmar operação por ANP/MAPA/CONAB.
- **Classificação e prioridade:** Restrita P0: teste, tamanho/custo e minimização/termos pendentes.
- **Riscos:** Em 07/12/2026, a ferramenta de pesquisa não expôs HTTP bruto e o ambiente de acesso direto falhou em DNS; não inventar 200/403. Robots.txt, limites de requisição, Cloudflare e eventual login A VERIFICAR no endpoint específico. Não contornar. Dados públicos sem cobrança de consulta anunciada; custo de processamento A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**PESQUISA COMPLEMENTAR (P0).** O caminho de dados abertos da RFB retornou 404, e as alternativas testadas deram 404 ou excederam o tempo limite. O ChatGPT deve informar a URL vigente do repositório mensal de CNPJ (com mês de referência). Conteúdo com dado pessoal (sócios): usar só os campos da empresa. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
