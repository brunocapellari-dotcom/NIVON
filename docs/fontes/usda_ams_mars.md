# Ficha de fonte: USDA AMS — MyMarketNews / MARS API

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** USDA Agricultural Marketing Service — https://mymarketnews.ams.usda.gov/mymarketnews-api ; catálogo/endpoints https://mymarketnews.ams.usda.gov/mymarketnews-api/reports ; autenticação https://mymarketnews.ams.usda.gov/mymarketnews-api/authentication .
- **O que mede (séries) e unidade:** Relatórios de preços físicos, ofertas, faixas e condições de mercado agro nos EUA; selecionar relatórios de grãos e oleaginosas. Unidades dependem do relatório (p. ex. USD/bushel ou USD/t); IDs de relatórios de soja/milho/trigo e suas unidades A VERIFICAR no catálogo autenticado. Não é CBOT nem USDA FAS export sales.
- **Frequência e horário de divulgação:** Diária, semanal ou outra conforme relatório; hora e calendário A VERIFICAR por slug.
- **Histórico disponível (desde quando) e como baixar o histórico:** API permite recuperar séries publicadas historicamente: https://mymarketnews.ams.usda.gov/mars-api/getting-started/technical-instructions . Início por relatório A VERIFICAR; selecionar datas/commodity conforme documentação, paginar e conservar os arquivos.
- **Formato e acesso:** API REST JSON (documentação v1.2 https://marsapi.ams.usda.gov/services/v1.2/reports), relatórios por slug_id ou slug_name; instruções também mencionam XLSX. Cadastro e chave pessoal requeridos (Basic auth com chave; não incluir segredo no GitHub). API não aceita chamada direta de navegador segundo https://mymarketnews.ams.usda.gov/mars-api/getting-started/basic-instructions .
- **Exemplo de campos:** Cabeçalho literal do catálogo de relatórios: slug_id; slug_name; report_name. Campos de preços do relatório escolhido A VERIFICAR; não assumir schema comum.
- **Termos de uso:** https://www.fsa.usda.gov/help/policies-and-links — literal da política USDA: “Information presented on the USDA website is considered public information and may be distributed or copied.” Política geral/atribuição USDA em https://www.usda.gov/about-usda/policies-and-links ; termos específicos da API sobre uso comercial e atribuição: termos não encontrados. Verificar direitos do relatório e terceiros antes de uso externo.
- **Revisões:** A VERIFICAR por relatório: correções e campo de revisão. Guardar publicação, referência, slug, resposta integral e SHA; manter correções distintas da primeira publicação.
- **Entidades:** Slug identifica relatório, não praça; identificação geográfica depende do relatório (mercado/localidade/estado). Mapeamento oficial de localidades A VERIFICAR.
- **Uso no NIVON:** Complementar CBOT e IMEA/CEPEA com preços físicos americanos e spreads/basis comparáveis por qualidade, praça e unidade; não duplicar ESR. Fonte potencial de features do IVO.
- **Riscos:** https://mymarketnews.ams.usda.gov/robots.txt não acessível; Cloudflare e limites de chamadas A VERIFICAR. Login/chave obrigatórios para API, não contornar. Schema heterogêneo e mudanças de versão; não publicar sem validar slug e unidade. Classificação: útil, condicionada ao cadastro, seleção de relatórios e licença.

**Homologação (Claude, 07/12/2026):** AVALIAR. Exige cadastro e chave pessoal; só vale se houver relatório físico EUA que os dados atuais não cobrem. A chave iria para Secret Manager, nunca para o repositório.
