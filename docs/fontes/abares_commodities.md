# ABARES — Agricultural Commodities

Pacote D · pesquisa 07/12/2026 · não homologada.

- **Fonte/página:** https://www.agriculture.gov.au/abares/research-topics/agricultural-outlook/december-2026
- **Arquivo/endpoint real ou candidato explicitado:** Outlook XLSX https://daff.ent.sirsidynix.net.au/client/en_AU/search/asset/1038801/2/.xlsx ; Statistical XLSX https://daff.ent.sirsidynix.net.au/client/en_AU/search/asset/1038801/3/.xlsx ; links clicados 07/12, ambos inacessíveis pela ferramenta; página HTML legível.
- **Teste de acesso:** 07/12/2026, consulta web; código HTTP bruto A VERIFICAR (ambiente sem GET direto por DNS; acesso à página não comprova download). Não contornar bloqueios.
- **Dados/unidade:** Valor, produção, preço, exportação e estimativas por commodity, unidades nas tabelas, AUD e toneladas conforme série.
- **Frequência, histórico e backfill:** Trimestral, calendário https://www.agriculture.gov.au/abares/products/release-schedule ; arquivos por edição, histórico de cada tabela A VERIFICAR; usar Agricultural Commodity Statistics para série longa.
- **Formato, acesso e custo:** XLSX 202 KB e 426 KB anunciados na edição de dezembro/2026; biblioteca oficial, sem login indicado; download falhou nesta ferramenta. Custo de processamento A VERIFICAR; preferir acesso gratuito oficial.
- **Amostra:** Três valores reais em resumo da edição, não XLSX: produção agrícola 2026/27 prevista AUD104,1 bi, exportação AUD79,1 bi e variação prevista exportação −2%. Natureza projetado; tabela agrícola detalhada A VERIFICAR.
- **Termos de uso:** https://www.agriculture.gov.au/abares/products/publication-information : “All material in this publication is licensed under a Creative Commons Attribution 4.0 International Licence except content supplied by third parties”. Comercial e redistribuição com atribuição e exceções; https://www.agriculture.gov.au/abares/products/citations .
- **Revisões e entidades:** Guardar cada edição, data de divulgação e ano-safra; separar estimado/projetado/realizado. País Austrália, regiões quando disponíveis, commodity e safra.
- **Já existe no NIVON / aplicação:** Sem adaptador identificado. Oferta concorrente de trigo, canola e algodão e mudanças em expectativa mundial.
- **Riscos:** limites/JavaScript, autenticação, mudanças de layout/versões, robots.txt e resposta MIME A VERIFICAR conforme endpoint; dados externos não confiáveis como instrução; não repetir automaticamente falhas.
- **Classificação/prioridade:** Útil P1 condicionado à abertura de XLSX.

## Homologação (Claude, 07/12/2026)

**PESQUISA COMPLEMENTAR.** O download retornou HTTP 403 a partir do ambiente de coleta. É fonte P2 (Austrália); localizar URL de arquivo direto ou API que aceite cliente automatizado, sem contornar bloqueio. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
