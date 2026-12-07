# Ficha de fonte: ANP — produção de biocombustíveis

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/producao-de-biocombustiveis
- **Arquivo/endpoint real:** https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis/producao-etanol-anidro-hidratado-m3-2012-2026.csv ; https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis/producao-biodiesel-m3-2024-2026.csv ; https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis/producao-biodiesel-m3-2005-2023.csv (nomes no índice https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis). Os dois primeiros foram abertos e a ferramenta não conseguiu ler CSV; terceiro identificado no índice, download A VERIFICAR.
- **O que mede (séries) e unidade:** Produção anidro/hidratado (m³) por UF, biodiesel B100 (m³); separação etanol de milho/cana exige matéria-prima ou série específica, não inferir pelo tipo de etanol. Pós-2021 biodiesel divulgado agregado, não prometer planta.
- **Frequência e horário de divulgação:** Mensal; arquivo atualizado 19/11/2026; horário A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Etanol 2012–2026; biodiesel 2005–2023 e 2024–2026, baixar ambos; verificar quebra de granularidade.
- **Formato e acesso:** CSV sem chave anunciada. Metadados https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis/metadados-producao-etanol.pdf e https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/arquivos-producao-de-biocombustiveis/metadados-prod-biodiesel-grande-regiao.pdf.
- **Exemplo de campos:** Cabeçalho documentado: ANO; MÊS; GRANDE REGIÃO; UNIDADE DA FEDERAÇÃO; PRODUTO; PRODUÇÃO. 3–5 linhas reais A VERIFICAR (CSV inacessível).
- **Termos de uso:** Rodapé gov.br: “Todo o conteúdo deste site está publicado sob a licença Creative Commons Atribuição-SemDerivações 3.0 Não Adaptada.” Atribuição obrigatória; uso comercial de cópia inalterada não é vedado pela licença, mas distribuição de adaptações não é autorizada por ela; confirmar aplicabilidade aos dados e permissões legais antes de publicar derivado. https://creativecommons.org/licenses/by-nd/3.0/deed.pt-br .
- **Revisões:** Metadados biodiesel classificam números como preliminares e sujeitos a ajustes; guardar competência, edição, SHA e mudança de granularidade.
- **Entidades:** UF/região; planta somente quando explicitamente publicada.
- **Já existe no NIVON?:** Nenhum adaptador específico localizado no inventário da branch; anp_lpc.py trata preço e anp_ppi.py trata PPI, não produção.
- **Uso no NIVON:** Qual a produção mensal de MT? Conta inversa de milho só após separar matéria-prima, com intervalo de rendimento.
- **Classificação e prioridade:** Útil P0 (download pendente).
- **Riscos:** Teste em 07/12/2026: leitura via pesquisa web; status HTTP bruto não exposto. GET direto no ambiente indisponível (falha DNS); não declarar 200 nem bloqueio do órgão. Repetir download e registrar status, tipo MIME e hash. robots.txt, Cloudflare, limites e horário A VERIFICAR; não contornar login, não confundir acesso público com licença. Custo de acesso observado: sem cobrança anunciada para páginas públicas; custo do processamento e direitos adicionais A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**APROVADA (P0), com correção de escopo.** Etanol: CSV por UF × mês, 2012 a 10/2026, só ANIDRO/HIDRATADO; **não separa milho de cana**, então a produção de etanol de milho em MT é estimada, não observada. Biodiesel 2024–2026: só por grande região, não por UF; MT não aparece isolado. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
