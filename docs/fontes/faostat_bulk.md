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
