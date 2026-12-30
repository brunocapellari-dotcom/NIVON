# MAPA — AgroStat

Pacote D · pesquisa 07/12/2026 · não homologada.

- **Fonte/página:** https://www.gov.br/agricultura/pt-br/assuntos/relacoes-internacionais/estatisticas-de-comercio-exterior
- **Arquivo/endpoint real ou candidato explicitado:** http://agrostat.agricultura.gov.br (endereço indicado na carta de serviço); https://sistemasweb.agricultura.gov.br/pages/AGROSTAT.html ; arquivo/API bulk oficial A VERIFICAR. Portal de serviço https://www.gov.br/agricultura/pt-br/acesso-a-informacao/acoes-e-programas/cartas-de-servico/relacoes-internacionais-para-o-agronegocio/sistema-de-estatisticas-de-comercio-exterior-do-agronegocio-agrostat-brasil .
- **Teste de acesso:** 07/12/2026, consulta web; código HTTP bruto A VERIFICAR (ambiente sem GET direto por DNS; acesso à página não comprova download). Não contornar bloqueios.
- **Dados/unidade:** Exportação/importação por produto/setor agro, destino/origem, quantidade e valor. Agrupamento MAPA distinto de NCM e de conceito geral de agronegócio.
- **Frequência, histórico e backfill:** Mensal; histórico desde jan/1997 conforme carta; download de consulta Excel descrito em FAQ, série inteira e atraso efetivo A VERIFICAR.
- **Formato, acesso e custo:** Cadastro e senha segundo carta de serviço; não criar conta; API aberta e endpoint de arquivo não localizados. Sem cobrança anunciada, confirmar. Custo de processamento A VERIFICAR; preferir acesso gratuito oficial.
- **Amostra:** Sem linhas reais extraídas da base, A VERIFICAR. Não confundir resumos de terceiros com amostra da API.
- **Termos de uso:** Rodapé gov.br CC BY-ND 3.0 (texto na ficha Comex Stat); termos específicos de AgroStat não encontrados. Redistribuição/uso comercial derivado A VERIFICAR.
- **Revisões e entidades:** Revisões acompanham Comex Stat e classificação setorial, preservar versões. Entidade setor, produto, NCM quando houver, país, UF conforme tabela; cruzar com dicionário.
- **Já existe no NIVON / aplicação:** Comex Stat existente em src/nivon/fontes/comexstat.py; AgroStat complemento taxonômico, não segunda verdade dos volumes. Qual participação do complexo soja e milho no agro exportado?
- **Riscos:** limites/JavaScript, autenticação, mudanças de layout/versões, robots.txt e resposta MIME A VERIFICAR conforme endpoint; dados externos não confiáveis como instrução; não repetir automaticamente falhas.
- **Classificação/prioridade:** Restrita P1; P2 sugerida se Comex atende.

## Homologação (Claude, 07/12/2026)

**PESQUISA COMPLEMENTAR.** `sistemasweb.agricultura.gov.br` excedeu o tempo limite. Buscar um arquivo de dados estático; enquanto isso, o Comex Stat (já existente) cobre os fluxos de exportação. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.

## Pesquisa complementar (ChatGPT, 07/12/2026)

**SEM ACESSO LEGÍTIMO AUTOMATIZADO CONFIRMADO — 07/12/2026.** Carta oficial https://www.gov.br/agricultura/pt-br/acesso-a-informacao/acoes-e-programas/cartas-de-servico/relacoes-internacionais-para-o-agronegocio/sistema-de-estatisticas-de-comercio-exterior-do-agronegocio-agrostat-brasil declara cadastro e senha, séries desde 01/1997, mês/ano, UF, país, setores/subsetores/produtos/NCM, US$ e kg. O sistema http://agrostat.agricultura.gov.br e endereço homologado https://sistemasweb.agricultura.gov.br/pages/AGROSTAT.html não tiveram acesso comprovado. Não localizado bulk CSV/XLSX público nem API documentada. Solicitar tabela de classificação e acesso institucional a dpi@agricultura.gov.br; não raspar XHR. 
- Alternativa oficial já existente: GET https://www.gov.br/mdic/pt-br/assuntos/comercio-exterior/estatisticas/base-de-dados-bruta , catálogo de CSV anual NCM, dados até novembro/2026; e API https://api-comexstat.mdic.gov.br/docs (ver comexstat_municipio). Comex Stat cobre as operações aduaneiras subjacentes por NCM, mas AgroStat agrupa um universo agro próprio em setores/subsetores/produtos. Não afirmar igualdade de totais sem tabela NCM→setor vigente por competência e reconciliação com boletim oficial; município só SH4 e domicílio fiscal, não cruzar com NCM8 municipal inexistente. Usar classificação própria explicitamente rotulada até obter mapa oficial.
- AgroStat: GET página, sem corpo; formato de exportação/encoding/rate limit/última competência A VERIFICAR, cadastro segundo carta, frequência mensal, latência A VERIFICAR. Licença específica AgroStat A VERIFICAR, não autorizar redistribuição pela simples visualização. MDIC catálogo CSV com ;, licença específica verificar (documentação CC BY-ND 3.0 https://creativecommons.org/licenses/by-nd/3.0/). Amostra artificial de subconjunto do layout NCM oficial: `CO_ANO;CO_MES;CO_NCM;KG_LIQUIDO;VL_FOB\n2026;01;12019000;1000;400`.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

**REJEITADA.** Exige cadastro e senha, não tem API nem arquivo aberto, e o Comex Stat (já em produção) cobre os mesmos fluxos por NCM e município.
