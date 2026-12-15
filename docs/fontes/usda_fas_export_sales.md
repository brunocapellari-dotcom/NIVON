# Ficha de fonte: USDA FAS — Export Sales Reporting (complemento)

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** USDA Foreign Agricultural Service — https://fas.usda.gov/data/databases-applications ; Open Data https://apps.fas.usda.gov/opendatawebv2/ ; Swagger https://apps.fas.usda.gov/opendata/swagger/ui/index .
- **O que mede (séries) e unidade:** Vendas líquidas semanais, embarques, acumulados e pendências por mercadoria, destino e marketing year; grãos normalmente em toneladas métricas, algodão e outros produtos têm unidades próprias. Valores líquidos podem ser negativos (cancelamentos). Vendas não equivalem a embarques. Fonte: https://apps.fas.usda.gov/info/factsheets/expsls.asp .
- **Frequência e horário de divulgação:** Normalmente quinta-feira 08:30 ET; feriados alteram calendário. Agenda oficial https://fas.usda.gov/ .
- **Histórico disponível (desde quando) e como baixar o histórico:** Consulta histórica por commodity/country/market year no portal Open Data; início de cada produto A VERIFICAR. Usar série histórica do próprio ESR, não PSD.
- **Formato e acesso:** API FAS com base api.fas.usda.gov conforme Open Data; catálogo já usa chave api.data.gov; não solicitar outra. Relatórios públicos HTML/PDF; endpoint exato e paginação seguir Swagger, autenticação real não testada.
- **Exemplo de campos:** Cabeçalho normalizado proposto: commodity_code; country_code; market_year; week_ending; net_sales; exports; outstanding_sales; unit. Nomes JSON reais A VERIFICAR; Swagger confirma parâmetros Commodity Code, Country Code e MarketYear.
- **Termos de uso:** https://www.usda.gov/about-usda/policies-and-links — literal: “Public domain information may be freely distributed or copied, but use of appropriate byline/photo/image credits is requested.” Política geral USDA, ressalva para material de terceiros. Cláusula específica sobre uso comercial da API ESR: termos não encontrados; verificar eventual condição da chave.
- **Revisões:** Sim, exportadores notificam cancelamentos e alterações de destino/declaração anterior (https://apps.fas.usda.gov/info/factsheets/expsls.asp). Preservar data de semana e divulgação, marketing year, resposta original e hash; controlar transferências de destino desconhecido para conhecido.
- **Entidades:** Códigos de mercadoria e país FAS, região e ano comercial; país desconhecido é categoria distinta; não confundir código FAS com ISO. Resolver listas oficiais no Swagger.
- **Uso no NIVON:** Já existe usda.export_sales, embarques_semana, compromissos_safra, vendas_pendentes, vendas_proxima_safra: complementar somente dimensão destino/country_code se ausente (China, México, desconhecido etc.) e vintages. Sem novo coletor ESR. Indicador de concorrência e demanda externa; nunca vendas brasileiras.
- **Riscos:** https://apps.fas.usda.gov/robots.txt não acessível; Cloudflare/rate limit A VERIFICAR. API documentada exige chave no projeto; não contornar. Classificação: útil (complemento, verificar schema e direitos específicos).

**Homologação (Claude, 07/12/2026):** EXISTENTE (`src/nivon/fontes/usda.py`, ESR por cultura e ano-safra, com chave api.data.gov). Nada a implementar.
