# Comissão Europeia — oleaginosas e cereais

Pacote D · pesquisa 07/12/2026 · não homologada.

- **Fonte/página:** https://agridata.ec.europa.eu/extensions/API_Documentation/oilseeds.html ; https://agridata.ec.europa.eu/extensions/API_Documentation/cereals.html
- **Arquivo/endpoint real ou candidato explicitado:** Base oficial mudou para https://api.tech.ec.europa.eu/agrifood ; especificações OpenAPI https://api.tech.ec.europa.eu/agrifood/v3/api-docs/oilseeds e https://api.tech.ec.europa.eu/agrifood/v3/api-docs/cereals (ambas abertas 07/12; inacessíveis via ferramenta, Swagger UI abriu sem texto). Caminho de dados GET correto A VERIFICAR no campo paths do OpenAPI; NÃO repetir /api/oilseeds/prices, previamente 404. https://agridata.ec.europa.eu/extensions/DataPortal/whatsnew.html .
- **Teste de acesso:** 07/12/2026, consulta web; código HTTP bruto A VERIFICAR (ambiente sem GET direto por DNS; acesso à página não comprova download). Não contornar bloqueios.
- **Dados/unidade:** Preços semanais oleaginosas por Estado-Membro e UE ponderada; proteicos mensal; cereais mercados e estágio da cadeia, produção/área/rendimento.
- **Frequência, histórico e backfill:** Semanal/mensal/anual conforme série. Histórico e atraso exatos A VERIFICAR por recurso; não fixar início.
- **Formato, acesso e custo:** API REST descrita no Swagger; formato/autenticação/limites A VERIFICAR. Consultar via UI oficial, exportação se disponível. Custo de processamento A VERIFICAR; preferir acesso gratuito oficial.
- **Amostra:** Sem linhas reais acessíveis. Campos efetivos e unidades A VERIFICAR, não inventar.
- **Termos de uso:** https://commission.europa.eu/legal-notice_en : “content owned by the EU on this website is licensed under the Creative Commons Attribution 4.0 International (CC BY 4.0) licence.” Comercial e redistribuição com atribuição, alterações e exceções; confirmar direitos de preços de terceiros.
- **Revisões e entidades:** Metadados de versão e correção A VERIFICAR. Entidades Estado-Membro, mercado, estágio FOB/silo, produto, unidade e semana; não equiparar FOB local.
- **Já existe no NIVON / aplicação:** Sem adaptador localizado. Comparar preço de óleo/farelo/cereais na UE e competitividade brasileira, sem tratar preços locais como CBOT.
- **Riscos:** limites/JavaScript, autenticação, mudanças de layout/versões, robots.txt e resposta MIME A VERIFICAR conforme endpoint; dados externos não confiáveis como instrução; não repetir automaticamente falhas.
- **Classificação/prioridade:** Restrita P1 até obter endpoint real de dados.

## Homologação (Claude, 07/12/2026)

**APROVADA (P1).** A documentação da API agrifood v3 responde 200, com rotas `/api/oilseeds/prices` e `/production`. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
