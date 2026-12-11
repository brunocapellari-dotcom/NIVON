# Ficha de fonte: AMIS — Market Monitor

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** Agricultural Market Information System, secretariado na FAO — https://www.amis-outlook.org/market-monitor ; descrição oficial https://www.fao.org/markets-and-trade/resources/newsletters/en ; agenda https://www.fao.org/statistics/data-releases/ .
- **O que mede (séries) e unidade:** Contexto internacional para trigo, milho, arroz e soja; balanço de oferta/demanda, produção, utilização, comércio e estoques, normalmente milhões de toneladas, além de sinais de preços e políticas. Unidades/tabelas exatas por edição A VERIFICAR; não confundir estimativas com realizado.
- **Frequência e horário de divulgação:** Mensal conforme calendário da FAO; meses sem edição e horário A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Arquivo por edição no índice AMIS (página indica Archive); primeira edição disponível A VERIFICAR. Baixar PDFs pela edição, nunca depender apenas do arquivo current.
- **Formato e acesso:** PDF e portal HTML; consulta pública, sem chave observada; endpoint estruturado do Monitor A VERIFICAR. A página índice não apresentou conteúdo legível nesta consulta.
- **Exemplo de campos:** Cabeçalho normalizado proposto: edicao; cultura; safra; indicador; valor; unidade; organismo_origem; natureza. Schema bruto A VERIFICAR.
- **Termos de uso:** termos não encontrados para AMIS Market Monitor (uso comercial, redistribuição, atribuição). Página da fonte https://www.amis-outlook.org/market-monitor . Não presumir que a licença de bases FAO se estenda a todo o boletim; referência geral https://www.fao.org/contact-us/terms/en/ .
- **Revisões:** Política formal A VERIFICAR; preservar cada edição e organismo responsável, comparar safras e números publicados sem substituir vintage anterior. URL current pode ser sobrescrita.
- **Entidades:** Mercadoria, país/região quando a edição discrimina e temporada; sem município/porto como chave do balanço. Manter organismo de origem para não somar estimativas alternativas.
- **Uso no NIVON:** Complemento interpretativo ao usda.wasde_* já catalogado, não novo WASDE: registrar diferenças entre instituições e risco político/comercial como sinal qualitativo, sem reproduzir textos.
- **Riscos:** https://www.amis-outlook.org/robots.txt não acessível nesta pesquisa; Cloudflare e autenticação de arquivos A VERIFICAR. HTML sem linhas legíveis; qualidade e estrutura PDF A VERIFICAR. Classificação: restrita até licença e acesso dos arquivos confirmados.

**Homologação (Claude, 07/12/2026):** RESERVA. PDF sem termos próprios; o balanço mundial vem melhor do USDA PSD (já no `usda.py`). Reavaliar só a AMIS Database (app.amis-outlook.org) se os termos FAO a cobrirem.
