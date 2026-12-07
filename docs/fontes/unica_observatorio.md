# Ficha de fonte: UNICA — Observatório da Cana e Bioenergia

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://observatoriodacana.com.br/
- **Arquivo/endpoint real:** https://observatoriodacana.com.br/arquivos/pdfs/2023/04/44e3035ee7fde214d3a491d84b291fe5.pdf (relatório safra 2022/23 posição final; conteúdo indexado; PDF bruto e screenshot A VERIFICAR).
- **O que mede (séries) e unidade:** Moagem (t), açúcar (t), etanol (L), ATR e mix, Centro-Sul; separar cana e milho nas tabelas específicas. Total pode incluir milho.
- **Frequência e horário de divulgação:** Quinzenal durante safra; posições finais anuais, horário A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Relatórios históricos; exemplo 2022/23 mostra série 2011/12–2022/23; arquivos anteriores e download integral A VERIFICAR.
- **Formato e acesso:** PDF público; API/CSV oficial A VERIFICAR.
- **Exemplo de campos:** Exemplo real da edição final 2022/23: moagem 548.276 mil t; açúcar 33.728 mil t; etanol total 28.912 milhões L. Projeção de três linhas, não série mensal.
- **Termos de uso:** termos não encontrados para uso comercial, redistribuição e atribuição; não copiar boletim integral.
- **Revisões:** Posições quinzenais e finais; guardar safra/posição/data e hash; revisões formais A VERIFICAR.
- **Entidades:** Centro-Sul, UF quando divulgado; sem planta individual.
- **Já existe no NIVON?:** Sem adaptador localizado.
- **Uso no NIVON:** Separar dinâmica de milho/cana e validar a sazonalidade de produção.
- **Classificação e prioridade:** Restrita P0; licença e formato.
- **Riscos:** Teste em 07/12/2026: leitura via pesquisa web; status HTTP bruto não exposto. GET direto no ambiente indisponível (falha DNS); não declarar 200 nem bloqueio do órgão. Repetir download e registrar status, tipo MIME e hash. robots.txt, Cloudflare, limites e horário A VERIFICAR; não contornar login, não confundir acesso público com licença. Custo de acesso observado: sem cobrança anunciada para páginas públicas; custo do processamento e direitos adicionais A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**APROVADA (P1, com ressalva).** A página "UNICA Data" responde 200. Confirmar o formato do download e os termos de uso antes do collector. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.
