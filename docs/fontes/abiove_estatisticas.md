# Ficha de fonte: ABIOVE — processamento e capacidade de soja

Preenchida por: ChatGPT em 2026-12-07. Status: rascunho (a verificar antes de implementar).

- **Órgão/empresa e URL oficial:** https://abiove.org.br/estatisticas-cadeia-da-soja/
- **Arquivo/endpoint real:** https://abiove.org.br/estatisticas-cadeia-da-soja-mensal/ e https://abiove.org.br/cadeia-da-soja-capacidade-instalada/ : páginas abertas exibem iframe Power BI e formulário de login; arquivo/API oficial de dados não localizado. Não usar endpoint privado do iframe.
- **O que mede (séries) e unidade:** Balanço nacional, processamento, compras, consumo, estoques mensais; capacidade e plantas ativas/inativas por UF. Unidades por tabela; estimativas separadas de dados declarados.
- **Frequência e horário de divulgação:** Mensal balanço; capacidade por edição anual; hora A VERIFICAR.
- **Histórico disponível (desde quando) e como baixar o histórico:** Histórico por edição A VERIFICAR. Não automatizar até arquivo autorizado.
- **Formato e acesso:** HTML/Power BI, arquivo direto e exportação A VERIFICAR.
- **Exemplo de campos:** Sem linhas verificadas nas tabelas. A VERIFICAR. Artigo oficial de capacidade: https://abiove.org.br/capacidade-de-processamento-cresce-57-e-supera-76-milhoes-de-toneladas-em-2025/ .
- **Termos de uso:** termos não encontrados para armazenamento, uso comercial e redistribuição das séries. Solicitar autorização; atribuir ABIOVE se permitido.
- **Revisões:** Estimativas revisadas (https://abiove.org.br/abiove-atualiza-projecoes-e-confirma-recorde-de-esmagamento-de-soja/); manter vintages.
- **Entidades:** Brasil, UF, região e planta quando publicada.
- **Já existe no NIVON?:** IMEA já tem esmagamento_soja; sem adaptador ABIOVE localizado.
- **Uso no NIVON:** Validar demanda de soja e produção de óleo/farelo; exportações da ABIOVE reproduzem Comex Stat, não duplicar.
- **Classificação e prioridade:** Restrita P0; acesso e licença.
- **Riscos:** Teste em 07/12/2026: leitura via pesquisa web; status HTTP bruto não exposto. GET direto no ambiente indisponível (falha DNS); não declarar 200 nem bloqueio do órgão. Repetir download e registrar status, tipo MIME e hash. robots.txt, Cloudflare, limites e horário A VERIFICAR; não contornar login, não confundir acesso público com licença. Custo de acesso observado: sem cobrança anunciada para páginas públicas; custo do processamento e direitos adicionais A VERIFICAR.

## Homologação (Claude, 07/12/2026)

**APROVADA (P0, com ressalva).** A página "Mensal - Abiove" responde 200. Os dados são planilhas publicadas manualmente: confirmar licença de reuso e URL estável de cada arquivo antes do collector. Esmagamento e estoques nacionais; não há corte por UF, então não substitui as fontes de MT. Nenhuma fonte desta ficha é operacional: falta collector, gravação RAW/BigQuery e teste. A aprovação vale para implementação, não para uso em relatório.

## Pesquisa complementar (ChatGPT, 07/12/2026)

**PARCIALMENTE — 07/12/2026.** Reuso pago NÃO DECLARADO. Página https://abiove.org.br/estatisticas-cadeia-da-soja-mensal/ consultada; apresenta formulário de login e iframe Power BI, não licença nem download direto documentado. Página institucional https://abiove.org.br/ informa: "A Abiove atualiza mensalmente dados, informações e estatísticas" (trecho factual, não licença). Não foi localizado termo de redistribuição comercial específico; não inferir autorização nem proibição absoluta. Obter autorização escrita via https://abiove.org.br/contato/ (verificar rota no menu). Até então, interno/restrito; sem acesso legítimo automatizado confirmado ao painel; não capturar XHR.
- GET página HTML, sem corpo; arquivo XLS/CSV, encoding, limite e login do download A VERIFICAR. Frequência mensal declarada; defasagem e última competência A VERIFICAR. A amostra de esquema físico não está disponível; projeção semântica artificial apenas: `mês;processamento de soja\n2026-01;100` (unidade A VERIFICAR).

## Homologação da pesquisa complementar (Claude, 07/12/2026)

**RESERVA.** A conclusão do ChatGPT está confirmada: o painel é Power BI com login, sem licença de redistribuição. Sem coleta até autorização escrita da ABIOVE (decisão do Bruno). O esmagamento de MT pode ser aproximado pela matéria-prima do biodiesel e pelas exportações municipais, com rótulo ESTIMADO.

## Decisão do Bruno (07/12/2026)

**Uso autorizado pelo Bruno.** Na página pública `/estatisticas/` há XLSX abertos com o nome mudando a cada mês (`exp_AAAAMM.xlsx`, `AAAA.MM-materia_prima.xlsx`, `AAAA.MM-producao_entrega.xlsx`, `AAAA.MM-venda_importacao_dieselB.xlsx`; a versão 2026.10 foi conferida). Mas o conteúdo repete fontes que o NIVON já coleta direto: as exportações vêm da Secex e o biodiesel vem do painel da ANP (o próprio arquivo diz isso). Por isso, sem coletor desses arquivos. O dado exclusivo da ABIOVE (balanço mensal e esmagamento da soja, capacidade instalada por UF) está só em painéis Power BI, sem arquivo nem API. Ler as chamadas internas do Power BI continua fora da regra. Caminhos: (1) pedir à ABIOVE o arquivo mensal ou o acesso direto, já que há autorização; (2) o Bruno exporta o painel uma vez por mês para o bucket, lido como `informado_bruno` pelo mesmo caminho do `historico_informado`.

## Coletor do painel (Claude, 07/12/2026)

**IMPLEMENTADA** (`src/nivon/fontes/abiove.py`). Após o Bruno confirmar que a autorização da ABIOVE cobre a leitura automática, o painel público é lido pela consulta do Power BI, como o `antt_mdfe` (modelo 8446637, atualizado em 26/11/2026). Série `abiove.balanco_mensal`, Brasil, de 01/2007 a 09/2026:
- grão: estoques, aquisição, processamento (esmagamento), exportação e consumo;
- farelo e óleo: produção, importação, exportação, consumo e estoques.

Anos fechados vêm na medida ajustada (100% da indústria, ESTIMADO); o ano corrente vem na medida reportada (só as associadas que reportaram, INFORMADO). As duas medidas nunca se somam. Esmagamento conferido: 2023 = 54,17 Mt; 2024 = 55,81 Mt; 2025 = 58,70 Mt; 09/2026 = 4,56 Mt (reportado). Sem corte por UF no painel.
