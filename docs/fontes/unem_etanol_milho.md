# Ficha de fonte: UNEM — etanol de milho

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://etanoldemilho.com.br/dados-setoriais/
- **Arquivo/endpoint real:** https://etanoldemilho.com.br/diversificacao-da-producao-e-novos-mercados-para-os-combustiveis-renovaveis-integram-os-temas-da-biofuels-academy-2026/ (HTML de publicação; arquivo estruturado não localizado). Página setorial contém imagens, não CSV.
- **O que mede (séries) e unidade:** Número de biorrefinarias, projetos, produção de etanol de milho, moagem, DDG/DDGS; capacidade MT por planta A VERIFICAR.
- **Frequência e horário de divulgação:** Publicação irregular, safra; horário A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Série histórica nos gráficos, download integral A VERIFICAR.
- **Formato e acesso:** HTML/imagens, sem API pública identificada.
- **Exemplo de campos:** Campos públicos reais de duas publicações, não série: página setorial informa 29 em operação/13 autorizadas/14 programadas; release 02/12/2026 informa 34/8/14. Datas de referência do mapa A VERIFICAR; não combinar.
- **Termos de uso:** Rodapé: “Todos os Direitos Reservados.” https://etanoldemilho.com.br/dados-setoriais/ ; termos não encontrados para uso comercial, redistribuição e atribuição de dados.
- **Revisões:** Mapa atualizado sem vintage evidente; divergência com release exige guardar data de cada edição e definição.
- **Entidades:** Biorrefinaria, município/UF quando mapa identificar; estágio de projeto distinto de operação.
- **Já existe no NIVON?:** Sem adaptador localizado.
- **Uso no NIVON:** Mapear expansão da demanda por milho, confrontar autorização ANP e produção real.
- **Classificação e prioridade:** Restrita P0; fonte especializada, não coletar automaticamente sem termos.
- **Riscos:** Teste em 07/12/2026: leitura via pesquisa web; status HTTP bruto não exposto. GET direto no ambiente indisponível (falha DNS); não declarar 200 nem bloqueio do órgão. Repetir download e registrar status, tipo MIME e hash. robots.txt, Cloudflare, limites e horário A VERIFICAR; não contornar login, não confundir acesso público com licença. Custo de acesso observado: sem cobrança anunciada para páginas públicas; custo do processamento e direitos adicionais A VERIFICAR.


**Alerta adicional (pacote E, 07/12/2026):** a abertura de https://etanoldemilho.com.br/produtos/ retornou conteúdo de apostas sem relação com UNEM. Não acessar automaticamente esse domínio nem confiar em dados indexados sem validação do domínio institucional atual. Manter bloqueada a coleta até identificar fonte autenticada. Não é evidência de comprometimento de todo o domínio; é divergência material do conteúdo retornado.

## Homologação (Claude, 07/12/2026)

**APROVADA (P0, com ressalva).** A página "Dados Setoriais | UNEM" responde 200 nesta auditoria. Dados publicados pela associação são declarados, não observados; confirmar licença. Atenção: a ficha de fatores relata conteúdo alheio em `/produtos/`; usar apenas a página de dados setoriais. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.

## Pesquisa complementar (ChatGPT, 07/12/2026)

**PARCIALMENTE — 07/12/2026.** Reuso pago NÃO DECLARADO. https://etanoldemilho.com.br/dados-setoriais/ apresenta "Biorrefinarias no Brasil" e "Produção Brasileira"; não localizamos licença de redistribuição nem termo específico. Esses trechos descrevem escopo, não autorização. Solicitar autorização escrita à associação via seu portal https://etanoldemilho.com.br/ ; uso externo bloqueado até decisão. Mapa e dados declarados setoriais, não série mensal observada de MT; consultar também MAPA/Conab conforme ficha anp_biocombustiveis_producao.
- GET HTML sem corpo, acesso público à página; arquivo estruturado, encoding, periodicidade, latência, última competência, limite e eventual cadastro A VERIFICAR. Amostra artificial semântica (não layout físico): `UF;status da unidade\nMT;EM OPERAÇÃO`. Não propor coleta de mídia sem licença.

## Homologação da pesquisa complementar (Claude, 07/12/2026)

**RESERVA.** Não há licença de reuso. Também perdeu necessidade: a ANP já separa o milho por UF (ficha anp_biocombustiveis_producao), então a UNEM fica só como contexto, sem coletor.

## Decisão do Bruno (07/12/2026)

**Uso autorizado pelo Bruno.** A página de dados setoriais só publica gráficos em imagem JPG (atualizados em 09/2025 e 06/2026), sem tabela nem arquivo. A moagem de milho e a produção de etanol por UF já vêm da ANP (`anp_biocombustiveis`), então não há coletor. Se a UNEM mandar as séries de DDG/DDGS em planilha, entram como `informado_bruno`.
