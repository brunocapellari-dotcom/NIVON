# FAOSTAT — downloads estatísticos

Pacote D · pesquisa 07/12/2026 · não homologada.

- **Fonte/página:** https://www.fao.org/faostat/en/
- **Arquivo/endpoint real ou candidato explicitado:** https://www.fao.org/faostat/en/docs/redoc-static.html ; API bulk metadata documentada https://faostatservices.fao.org/api/v1/en/bulkdownloads/QCL/ ; ZIP candidato https://bulks-faostat.fao.org/production/Production_Crops_Livestock_E_All_Data_(Normalized).zip aberto 07/12 mas ferramenta não acessou; URL exata vigente do ZIP deve ser resolvida do catálogo oficial (não assumir padrão).
- **Teste de acesso:** 07/12/2026, consulta web; código HTTP bruto A VERIFICAR (ambiente sem GET direto por DNS; acesso à página não comprova download). Não contornar bloqueios.
- **Dados/unidade:** Produção, área, produtividade, comércio, fertilizantes, preços ao produtor. Domínios, item, elemento, país, ano, unidade e flag.
- **Frequência, histórico e backfill:** Anual por domínio (algumas séries mensais), história geral desde 1961; início específico por série A VERIFICAR. Download bulk via portal e catálogo, partições por domínio.
- **Formato, acesso e custo:** ZIP CSV e API. Claude testou API 401: requer token. Portal FAOSTAT anuncia Developer Portal; criar conta pessoal/autorizada e obter token seguindo documentação oficial; fluxo de concessão e cotas A VERIFICAR. Não automatizar cadastro; bulk preferencial. Custo de processamento A VERIFICAR; preferir acesso gratuito oficial.
- **Amostra:** 3–5 linhas reais A VERIFICAR; esquema candidato Area Code, Item Code, Element Code, Year, Unit, Value, Flag; validar com ZIP real.
- **Termos de uso:** https://www.fao.org/contact-us/terms/db-terms-of-use/en/ : CC BY 4.0 confirmado na homologação anterior, salvo exceções do conjunto/terceiros. Atribuição FAO, alterações, licença; uso comercial e redistribuição permitidos para dados cobertos, não presumir cobertura de domínio específico. Trecho literal adicional A VERIFICAR.
- **Revisões e entidades:** Revisões retroativas e flags estimado/oficial; manter versão do ZIP, data de extração e flags. País/área FAO e código M49 quando disponível; mapeamento de item, unidade e domínio.
- **Já existe no NIVON / aplicação:** Não localizado adaptador FAOSTAT; IBGE/USDA já cobrem outros recortes. Comparar produtividade e dependência de fertilizantes entre países sem confundir safra com ano civil.
- **Riscos:** limites/JavaScript, autenticação, mudanças de layout/versões, robots.txt e resposta MIME A VERIFICAR conforme endpoint; dados externos não confiáveis como instrução; não repetir automaticamente falhas.
- **Classificação/prioridade:** Útil P1; confirmar arquivo e token.

## Homologação (Claude, 07/12/2026)

**PESQUISA COMPLEMENTAR.** O download em lote retornou HTTP 401 (token exigido). Confirmar se existe um bulk público sem login; se exigir credencial, a fonte fica RESERVA até haver conta institucional. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.

## Pesquisa complementar (ChatGPT, 07/12/2026)

**PARCIALMENTE — 07/12/2026.** A FAO lançou portal oficial em 13/04/2026: https://www.fao.org/statistics/highlights-archive/highlights-detail/faostat-launches-a-new-api-developer-portal-to-make-data-access-easier/en . Documentação https://www.fao.org/faostat/en/docs/redoc-static.html descreve autenticação e GET bulkdownloads por domínio; o 401 homologado permanece. Acesso via conta no https://www.fao.org/faostat/en/#developer-portal , seguir cadastro e fluxo de autenticação publicado; host e tempo de expiração em produção, limites e condições de cadastro institucional A VERIFICAR. Não automatizar login pessoal nem gravar segredos.
- Bulk anônimo candidato, documentado por pacote externo https://github.com/cran/FAOSTAT/blob/master/R/faostat_bulk_download.R : GET https://bulks-faostat.fao.org/production/datasets_E.xml (manifesto) e https://bulks-faostat.fao.org/production/Production_Crops_Livestock_E_All_Data_(Normalized).zip (QCL); caminho legado https://fenixservices.fao.org/faostat/static/bulkdownloads/ . Manifesto e diretório não recuperados pelo navegador; download ZIP sem login **A VERIFICAR**, não repetir 401 como prova do ZIP nem garantir que está aberto. QCL contém matérias fora do escopo: somente selecionar dados de culturas, não incorporar pecuária. Se acesso exigir conta institucional, RESERVA.
- GET sem corpo, ZIP/CSV normalizado; encoding, separador e cabeçalho literal A VERIFICAR. API JSON/CSV. Último período oficial de produção agrícola confirmado: 2024, release 31/12/2025, próximo previsto dezembro/2026 (https://www.fao.org/statistics/highlights-archive/highlights-detail/agricultural-production-statistics-2010-2024/en e https://www.fao.org/statistics/events/events-detail/agricultural-production-statistics-2010-2025.-december-2025-update/). Competência interna do ZIP A VERIFICAR; frequência anual, defasagem por domínio. Limites anônimos não confirmados.
- Licença https://www.fao.org/contact-us/terms/db-terms-of-use/ : CC BY 4.0 salvo exceções de metadados; proíbe promoção de empresa/produto ou aparência de endosso FAO; verificar terceiros e uso comercial específico. Amostra artificial de projeção semântica (layout físico A VERIFICAR): `Area;Item;Element;Year;Unit;Value\nBRAZIL;SOYBEANS;PRODUCTION;2024;t;1000`.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

**APROVADA tecnicamente, P2.** Sem login: `datasets_E.xml` responde 200 e o ZIP `Production_Crops_Livestock_E_All_Data_(Normalized).zip` também (33,9 MB, modificado em 31/12/2025, dados até 2024). O 401 anterior era da API, não do bulk. Anual e defasado; sem uso nas funcionalidades atuais. Ao implementar, filtrar só culturas, sem pecuária.
