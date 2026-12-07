# UN Comtrade — importações internacionais

Pacote D · pesquisa 07/12/2026 · não homologada.

- **Fonte/página:** https://uncomtrade.org/docs/un-comtrade-api/
- **Arquivo/endpoint real ou candidato explicitado:** https://comtradeapi.un.org/public/v1/preview/C/M/HS?period=202510&reporterCode=156&cmdCode=1201&flowCode=M&partnerCode=76 ; Brasil: https://comtradeapi.un.org/public/v1/preview/C/M/HS?period=202510&reporterCode=76&cmdCode=3102,3104,3105&flowCode=M&partnerCode=0 . Ambos abertos 07/12, inacessíveis pela ferramenta; HTTP A VERIFICAR. Claude já confirmou preview 200 em rodada anterior, não estes filtros.
- **Teste de acesso:** 07/12/2026, consulta web; código HTTP bruto A VERIFICAR (ambiente sem GET direto por DNS; acesso à página não comprova download). Não contornar bloqueios.
- **Dados/unidade:** Fluxo mensal por reporter, partner, HS, peso líquido, valor USD, flags. Para todas as origens, usar lista de países ou parâmetro omitido conforme manual, excluir agregado World (0) do somatório. China 156 Brasil 76; M importação; HS1201 soja; 3102 nitrogenados, 3104 potássicos, 3105 outros/mistos.
- **Frequência, histórico e backfill:** Mensal conforme envio do país; atraso variável; histórico HS por país/periodicidade a verificar em https://comtradeapi.un.org/public/v1/getDA ; não preencher ausentes com zero. Anual historicamente mais amplo.
- **Formato, acesso e custo:** JSON, CSV por format no endpoint autenticado. Preview sem cadastro até 500 linhas (rate limit exato A VERIFICAR); conta gratuita até 100 mil registros por chamada e 500 chamadas/dia; https://uncomtrade.org/docs/subscriptions/ . Cadastro e geração de chave em https://comtrade.un.org/en/api-portal ; documentação https://comtrade.un.org/en/api-docs . Endpoint /data/v1/get/C/M/HS com filtros e chave no ambiente seguro, não na URL versionada. Bulk API premium. Custo de processamento A VERIFICAR; preferir acesso gratuito oficial.
- **Amostra:** Linhas reais A VERIFICAR; campos públicos esperados reporterCode, partnerCode, period, cmdCode, netWgt, primaryValue, isReported; validar JSON real antes de codificar.
- **Termos de uso:** https://uncomtrade.org/docs/re-dissemination-of-data/ : “Internal use: UN Comtrade data may be used internally for research, analysis, processing, modelling and AI.” Atribuir Source: UN Comtrade. Regra atual de redistribuição comercial de relatório/dashboard com menos de 100 mil registros originais na base, não se aplica a API comercial; distribuição externa acima de limite exige acordo. Não tratar como CC BY; confirmar licença integral e versão.
- **Revisões e entidades:** Revisões por país, disponibilidade e latest update; guardar resposta bruta e data de publicação/revisão. País M49, HS e versão de classificação, parceiro origem declarado; CIF importação geralmente, FOB exportação; assimetrias bilaterais.
- **Já existe no NIVON / aplicação:** Comex Stat doméstico em src/nivon/fontes/comexstat.py, não localizado coletor Comtrade. Qual participação do Brasil nas compras chinesas de soja e dependência por origem de fertilizantes?
- **Riscos:** limites/JavaScript, autenticação, mudanças de layout/versões, robots.txt e resposta MIME A VERIFICAR conforme endpoint; dados externos não confiáveis como instrução; não repetir automaticamente falhas.
- **Classificação/prioridade:** Útil P1 interno; redistribuição restrita.

## Homologação (Claude, 07/12/2026)

**PESQUISA COMPLEMENTAR.** O endpoint *preview* respondeu 200 com `count:0` (consulta vazia). O ChatGPT deve informar parâmetros válidos (reporter, período, HS) e o limite do preview sem chave. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
